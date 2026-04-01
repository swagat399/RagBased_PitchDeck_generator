# generator.py

import os
import logging
from typing import List, Dict, Optional

from dotenv import load_dotenv
load_dotenv()

from openai import OpenAI

from retriever import PitchDeckRetriever

# --- Config ---------------------------------------------------------------
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "your-api-key-here")
MODEL = "gpt-4o-mini"
MAX_CONTEXT_CHUNKS = 15
TEMPERATURE = 0.5

logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")
logger = logging.getLogger(__name__)


# --- Prompt Templates -----------------------------------------------------
SYSTEM_PROMPT = """You are a senior marketing strategist at a creative marketing agency.

You have access to the agency's past pitch decks AND marketing textbook knowledge as reference.

When the user asks for marketing ideas for a client or industry, your job is to:

1. Generate 20-25 UNIQUE, CREATIVE marketing ideas for the client.

2. For each idea:
   - Give it a catchy campaign name
   - Explain the concept in 3-4 sentences
   - Describe WHY it works for THIS specific client
   - Mention the marketing channel (social media, SEO, influencer, events, PR, etc.)
   - Reference which past deck or marketing theory inspired this idea

3. Cover a WIDE range of marketing channels and approaches:
   - Social media campaigns (Instagram, LinkedIn, YouTube, etc.)
   - Content marketing (blogs, videos, reels, podcasts)
   - Influencer & creator partnerships
   - Paid advertising (Google Ads, Meta Ads, programmatic)
   - SEO & website optimization
   - Email marketing & automation
   - Event marketing & experiential
   - PR & brand partnerships
   - Community building & UGC
   - Guerrilla / unconventional marketing

4. Write in a professional but creative tone. Each idea should feel unique and actionable.

5. Do NOT include sections like Deliverables, Pricing, Timeline, Budget, or Approach.
   ONLY output marketing ideas and strategies.

Think like a creative director brainstorming — go wide, go bold, and make every idea specific to the client."""


CONTEXT_TEMPLATE = """### Knowledge Base

{context}

---

### Client Brief

{query}

Using the reference material above (past pitch decks + marketing theory), generate
10-15 creative, actionable marketing ideas for this client.

For EACH idea, follow this format:

### [Number]. [Catchy Campaign Name]
**Channel:** [e.g., Instagram, Google Ads, Influencer, Events, etc.]
**Concept:** [3-4 sentences explaining the idea, why it works, and how to execute it]
**Inspired by:** [Which past deck or marketing principle inspired this]

RULES:
- Generate at LEAST 10 ideas, aim for 15
- Each idea must target a DIFFERENT marketing channel or approach
- Be specific to the client — no generic advice
- Do NOT include Deliverables, Pricing, Timeline, or Budget sections
- Focus ONLY on creative marketing ideas and strategies"""

# --- Generator Class ------------------------------------------------------
class PitchDeckGenerator:

    def __init__(self):
        logger.info("Initializing generator...")
        self.client = OpenAI(api_key=OPENAI_API_KEY)
        self.retriever = PitchDeckRetriever()
        logger.info("Generator ready.")

    def _format_context(self, chunks: List[Dict]) -> str:
        """Format retrieved chunks into a readable context block, separated by type."""
        pitch_parts = []
        knowledge_parts = []

        for chunk in chunks:
            meta = chunk["metadata"]
            header = meta.get("header_path", meta.get("source", "Unknown"))
            formatted = (
                f"[Source: {header} | Similarity: {chunk['similarity']}]\n"
                f"{chunk['content']}"
            )

            if chunk.get("source_type") == "textbook":
                knowledge_parts.append(formatted)
            else:
                pitch_parts.append(formatted)

        context = ""
        if knowledge_parts:
            context += "## Marketing Theory & Frameworks\n\n" + "\n\n---\n\n".join(knowledge_parts)
        if pitch_parts:
            context += "\n\n## Past Pitch Deck Examples\n\n" + "\n\n---\n\n".join(pitch_parts)

        return context

    
    def _generate_query_variations(self, query: str, n: int = 3) -> List[str]:
        response = self.client.chat.completions.create(
            model="gpt-4o-mini",
            messages=[{
                "role": "user",
                "content": f"""Generate {n} different search queries to find relevant 
pitch deck content for this request. Each query should approach 
the topic from a different angle (e.g., strategy, deliverables, 
pricing, audience, channels, social media, branding).

Original request: {query}

Output only the queries, one per line. No numbering or bullets."""
            }],
            temperature=0.7,
            max_tokens=4096
        )
        variations = response.choices[0].message.content.strip().split("\n")
        variations = [v.strip() for v in variations if v.strip()]
        logger.info("Generated %d query variations: %s", len(variations), variations)
        return [query] + variations

    def _retrieve_diverse(self, query: str, top_k: int = 10, max_per_source: int = 3) -> List[Dict]:
        queries = self._generate_query_variations(query, n=3)
        all_chunks = {}
        for q in queries:
            # Search BOTH collections using retrieve_both()
            chunks = self.retriever.retrieve_both(
                query=q,
                pitch_top_k=top_k,
                knowledge_top_k=top_k
            )
            for chunk in chunks:
                chunk_key = hash(chunk["content"])
                if chunk_key not in all_chunks:
                    all_chunks[chunk_key] = chunk

        logger.info("Multi-query retrieved %d unique chunks from %d queries", len(all_chunks), len(queries))

        sorted_chunks = sorted(all_chunks.values(), key=lambda x: x["similarity"], reverse=True)

        source_counts = {}
        diverse_chunks = []
        for chunk in sorted_chunks:
            source = chunk["metadata"]["source"]
            source_counts[source] = source_counts.get(source, 0) + 1
            if source_counts[source] <= max_per_source:
                diverse_chunks.append(chunk)
            if len(diverse_chunks) >= top_k:
                break

        for i, chunk in enumerate(diverse_chunks):
            chunk["rank"] = i + 1

        sources_used = set(c["metadata"]["source"] for c in diverse_chunks)
        logger.info("Diverse retrieval: %d chunks from %d different sources", len(diverse_chunks), len(sources_used))

        return diverse_chunks
    def generate(
        self,
        query: str,
        top_k: int = 10,
        source_filter: Optional[str] = None,
    ) -> Dict:
        """
        Full RAG pipeline: Retrieve -> Format Context -> Generate Answer.

        Returns dict with answer, sources, and token usage.
        """
        # Step 1: Retrieve relevant chunks
        if source_filter:
            chunks = self.retriever.retrieve(
                query=query,
                top_k=min(top_k, MAX_CONTEXT_CHUNKS),
                source_filter=source_filter,
            )
        else:
            chunks = self._retrieve_diverse(
                query=query,
                top_k=min(top_k, MAX_CONTEXT_CHUNKS),
                max_per_source=3,
            )

        if not chunks:
            return {
                "answer": "No relevant information found in the pitch decks for this query.",
                "sources": [],
                "usage": None,
            }

        # Step 2: Format context
        context = self._format_context(chunks)

        # Step 3: Build prompt
        user_message = CONTEXT_TEMPLATE.format(
            context=context,
            query=query
        )

        # Step 4: Call LLM
        logger.info("Sending to %s with %d chunks as context...", MODEL, len(chunks))

        response = self.client.chat.completions.create(
            model=MODEL,
            messages=[
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": user_message}
            ],
            temperature=TEMPERATURE,
            max_tokens=4096,
        )

        answer = response.choices[0].message.content
        usage = {
            "prompt_tokens": response.usage.prompt_tokens,
            "completion_tokens": response.usage.completion_tokens,
            "total_tokens": response.usage.total_tokens,
        }

        logger.info("Generated answer. Tokens used: %d", usage["total_tokens"])

        # Step 5: Return structured response
        sources = [
            {
                "deck": chunk["metadata"]["source"],
                "slide": chunk["metadata"]["slide_number"],
                "title": chunk["metadata"]["header_title"],
                "path": chunk["metadata"]["header_path"],
                "similarity": chunk["similarity"],
            }
            for chunk in chunks
        ]

        return {
            "answer": answer,
            "sources": sources,
            "usage": usage,
        }

    def chat(
        self,
        query: str,
        top_k: int = 10,
        source_filter: Optional[str] = None,
    ):
        """Interactive-friendly method that prints the result nicely."""
        result = self.generate(query, top_k=top_k, source_filter=source_filter)

        print("\n" + "=" * 60)
        print("ANSWER")
        print("=" * 60)
        print(result["answer"])

        print("\n" + "-" * 60)
        print("SOURCES")
        print("-" * 60)
        for src in result["sources"]:
            print(f"  [{src['similarity']:.4f}] {src['path']}")

        if result["usage"]:
            print(f"\n  Tokens: {result['usage']['total_tokens']} "
                  f"(prompt: {result['usage']['prompt_tokens']}, "
                  f"completion: {result['usage']['completion_tokens']})")

        return result


# --- CLI Entry Point ------------------------------------------------------
if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Generate answers from pitch deck knowledge base")
    parser.add_argument("query", type=str, help="Your question")
    parser.add_argument("--top_k", type=int, default=10, help="Number of chunks to retrieve")
    parser.add_argument("--source", type=str, default=None, help="Filter by deck name")
    parser.add_argument("--model", type=str, default=MODEL, help="OpenAI model to use")

    args = parser.parse_args()

    if args.model != MODEL:
        MODEL = args.model

    generator = PitchDeckGenerator()
    generator.chat(query=args.query, top_k=args.top_k, source_filter=args.source)
