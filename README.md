PitchRAG is a Retrieval-Augmented Generation (RAG) pipeline built for marketing agencies. It ingests your past PowerPoint pitch decks and marketing PDF textbooks into a ChromaDB vector store, then uses OpenAI embeddings + GPT-4o-mini to generate 15–20 unique, channel-specific marketing ideas for any new client brief — automatically exported as a ready-to-present .pptx file.
Key features:

Semantic chunking of PPTX slides with zero-shot slide-type classification (BART)
Dual-collection retrieval across pitch decks and marketing knowledge bases
Multi-query RAG with source diversity to reduce repetition
Auto-generated PowerPoint output with one slide per campaign idea
CLI support for ingestion, querying, and generation
