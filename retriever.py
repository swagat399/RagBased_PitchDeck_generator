# retriever.py

import os
import logging
from typing import List, Dict, Optional

import chromadb
from chromadb.utils import embedding_functions
from dotenv import load_dotenv

load_dotenv()

# --- Config ---------------------------------------------------------------
CHROMA_DB_PATH = "./chroma_db"
COLLECTION_NAME = "pitch_deck_chunks"
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")

logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")
logger = logging.getLogger(__name__)


# --- Retriever Class ------------------------------------------------------
class PitchDeckRetriever:

    def __init__(self):
        logger.info("Initializing retriever...")
        self.openai_ef = embedding_functions.OpenAIEmbeddingFunction(
            api_key=OPENAI_API_KEY,
            model_name="text-embedding-3-small"
        )
        self.client = chromadb.PersistentClient(path=CHROMA_DB_PATH)
        self.collection = self.client.get_or_create_collection(
            name=COLLECTION_NAME,
            metadata={"hnsw:space": "cosine"},
            embedding_function=self.openai_ef
        )

        self.knowledge_collection = self.client.get_or_create_collection(
            name="marketing_knowledge",
            metadata={"hnsw:space": "cosine"},
            embedding_function=self.openai_ef
        )

        logger.info("Retriever ready. Pitches: %d chunks | Knowledge: %d chunks.",
                     self.collection.count(), self.knowledge_collection.count())

    # --- Core Retrieval ---------------------------------------------------
    def retrieve(
        self,
        query: str,
        top_k: int = 5,
        source_filter: Optional[str] = None,
        slide_filter: Optional[int] = None,
        title_filter: Optional[str] = None,
    ) -> List[Dict]:
        where_filter = self._build_filter(source_filter, slide_filter, title_filter)

        # ChromaDB auto-embeds the query via OpenAI
        results = self.collection.query(
            query_texts=[query],
            n_results=top_k,
            where=where_filter,
            include=["documents", "metadatas", "distances"]
        )

        chunks = []
        if results["documents"] and results["documents"][0]:
            for i in range(len(results["documents"][0])):
                distance = results["distances"][0][i]
                similarity = 1 - distance

                chunks.append({
                    "content": results["documents"][0][i],
                    "metadata": results["metadatas"][0][i],
                    "similarity": round(similarity, 4),
                    "rank": i + 1,
                })

        logger.info("Query: '%s' | Results: %d | Top similarity: %.4f",
                     query, len(chunks), chunks[0]["similarity"] if chunks else 0)

        return chunks
    
        # --- Dual Collection Retrieval ----------------------------------------

    def retrieve_both(
        self,
        query: str,
        pitch_top_k: int = 5,
        knowledge_top_k: int = 5,
    ) -> List[Dict]:
        """Retrieve from both pitch decks AND marketing knowledge."""

        all_chunks = []

        # Search pitch decks
        pitch_results = self.collection.query(
            query_texts=[query],
            n_results=pitch_top_k,
            include=["documents", "metadatas", "distances"]
        )
        if pitch_results["documents"] and pitch_results["documents"][0]:
            for i in range(len(pitch_results["documents"][0])):
                distance = pitch_results["distances"][0][i]
                all_chunks.append({
                    "content": pitch_results["documents"][0][i],
                    "metadata": pitch_results["metadatas"][0][i],
                    "similarity": round(1 - distance, 4),
                    "source_type": "pitch_deck",
                    "rank": 0,
                })

        # Search textbook knowledge
        knowledge_results = self.knowledge_collection.query(
            query_texts=[query],
            n_results=knowledge_top_k,
            include=["documents", "metadatas", "distances"]
        )
        if knowledge_results["documents"] and knowledge_results["documents"][0]:
            for i in range(len(knowledge_results["documents"][0])):
                distance = knowledge_results["distances"][0][i]
                all_chunks.append({
                    "content": knowledge_results["documents"][0][i],
                    "metadata": knowledge_results["metadatas"][0][i],
                    "similarity": round(1 - distance, 4),
                    "source_type": "textbook",
                    "rank": 0,
                })

        # Sort all by similarity and re-rank
        all_chunks.sort(key=lambda x: x["similarity"], reverse=True)
        for i, chunk in enumerate(all_chunks):
            chunk["rank"] = i + 1

        logger.info("Dual retrieval: %d pitch + %d knowledge chunks for '%s'",
                     len(pitch_results["documents"][0]) if pitch_results["documents"] else 0,
                     len(knowledge_results["documents"][0]) if knowledge_results["documents"] else 0,
                     query)

        return all_chunks


    # --- Filter Builder ---------------------------------------------------
    def _build_filter(self, source_filter, slide_filter, title_filter):
        conditions = []
        if source_filter:
            conditions.append({"source": source_filter})
        if slide_filter:
            conditions.append({"slide_number": slide_filter})
        if title_filter:
            conditions.append({"header_title": title_filter})

        if not conditions:
            return None
        if len(conditions) == 1:
            return conditions[0]
        return {"$and": conditions}

    # --- Get Available Sources --------------------------------------------
        # --- Get Available Sources --------------------------------------------

    def list_sources(self) -> Dict:
        pitch_data = self.collection.get(include=["metadatas"])
        pitch_sources = sorted(set(m["source"] for m in pitch_data["metadatas"]))

        knowledge_data = self.knowledge_collection.get(include=["metadatas"])
        knowledge_sources = sorted(set(m["source"] for m in knowledge_data["metadatas"]))

        return {
            "pitch_decks": pitch_sources,
            "books": knowledge_sources
        }

    # --- Pretty Print Results ---------------------------------------------
    def print_results(self, chunks: List[Dict]):
        if not chunks:
            print("No results found.")
            return

        for chunk in chunks:
            meta = chunk["metadata"]
            print(f"\n[{chunk['rank']}] Similarity: {chunk['similarity']:.4f}")
            print(f"    Source: {meta['header_path']}")
            print(f"    Content: {chunk['content'][:200]}...")
            print("-" * 60)


# --- CLI Entry Point ------------------------------------------------------
if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Query pitch deck chunks from ChromaDB")
    parser.add_argument("query", type=str, help="Search query")
    parser.add_argument("--top_k", type=int, default=5, help="Number of results")
    parser.add_argument("--source", type=str, default=None, help="Filter by deck name")
    parser.add_argument("--slide", type=int, default=None, help="Filter by slide number")
    parser.add_argument("--title", type=str, default=None, help="Filter by slide title")
    parser.add_argument("--sources", action="store_true", help="List all available deck names")

    args = parser.parse_args()

    retriever = PitchDeckRetriever()

    if args.sources:
        sources = retriever.list_sources()
        print("\nPitch Decks:")
        for name in sources["pitch_decks"]:
            print(f"  - {name}")
        print("\nBooks:")
        for name in sources["books"]:
            print(f"  - {name}")

    else:
        chunks = retriever.retrieve(
            query=args.query,
            top_k=args.top_k,
            source_filter=args.source,
            slide_filter=args.slide,
            title_filter=args.title,
        )
        retriever.print_results(chunks)
