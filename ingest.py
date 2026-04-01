# ingest.py

import os
import hashlib
import logging
from typing import List, Dict

import chromadb
from chromadb.utils import embedding_functions
from dotenv import load_dotenv

from chunker import PPTHeaderChunker,PDFChunker

load_dotenv()

# --- Config ---------------------------------------------------------------
CHROMA_DB_PATH = "./chroma_db"
COLLECTION_NAME = "pitch_deck_chunks"
DECKS_FOLDER = "./past_pitches"
BATCH_SIZE = 64
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")

logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")
logger = logging.getLogger(__name__)


# --- Initialize Components ------------------------------------------------
def get_openai_ef():
    return embedding_functions.OpenAIEmbeddingFunction(
        api_key=OPENAI_API_KEY,
        model_name="text-embedding-3-small"
    )


def get_chroma_collection():
    client = chromadb.PersistentClient(path=CHROMA_DB_PATH)
    collection = client.get_or_create_collection(
        name=COLLECTION_NAME,
        metadata={"hnsw:space": "cosine"},
        embedding_function=get_openai_ef()
    )
    return client, collection


def get_chunker():
    return PPTHeaderChunker(max_chunk_size=1000, chunk_overlap=100)


# --- Deduplication --------------------------------------------------------
def generate_chunk_id(source: str, slide_number: int, chunk_index: int) -> str:
    raw = f"{source}::slide_{slide_number}::chunk_{chunk_index}"
    return hashlib.md5(raw.encode()).hexdigest()


def is_deck_already_ingested(collection, deck_name: str) -> bool:
    try:
        results = collection.get(
            where={"source": deck_name},
            limit=1
        )
        return len(results["ids"]) > 0
    except Exception:
        return False


# --- Core Ingestion -------------------------------------------------------
def ingest_deck(
    filepath: str,
    chunker: PPTHeaderChunker,
    collection,
    force: bool = False
) -> int:
    deck_name = os.path.splitext(os.path.basename(filepath))[0]

    if not force and is_deck_already_ingested(collection, deck_name):
        logger.info("Skipping '%s' -- already ingested. Use force=True to re-ingest.", deck_name)
        return 0

    if force:
        try:
            old = collection.get(where={"source": deck_name})
            if old["ids"]:
                collection.delete(ids=old["ids"])
                logger.info("Deleted %d old chunks for '%s'", len(old["ids"]), deck_name)
        except Exception:
            pass

    # Step 1: Chunk
    logger.info("Chunking '%s'...", filepath)
    chunks: List[Dict] = chunker.chunk_from_file(filepath)

    if not chunks:
        logger.warning("No chunks extracted from '%s'", filepath)
        return 0

    logger.info("%d chunks created", len(chunks))

    # Step 2: Prepare data
    ids = []
    metadatas = []
    documents = [chunk["content"] for chunk in chunks]

    for i, chunk in enumerate(chunks):
        chunk_id = generate_chunk_id(
            source=chunk["metadata"]["source"],
            slide_number=chunk["metadata"]["slide_number"],
            chunk_index=i
        )
        ids.append(chunk_id)

        metadatas.append({
            "source": chunk["metadata"]["source"],
            "slide_number": chunk["metadata"]["slide_number"],
            "header_title": chunk["metadata"]["header_title"],
            "has_speaker_notes": chunk["metadata"]["has_speaker_notes"],
            "header_path": chunk["metadata"]["header_path"],
        })

    # Step 3: Store in batches (ChromaDB auto-embeds via OpenAI)
    logger.info("Embedding via OpenAI + storing in ChromaDB...")
    for start in range(0, len(ids), BATCH_SIZE):
        end = start + BATCH_SIZE
        collection.add(
            ids=ids[start:end],
            documents=documents[start:end],
            metadatas=metadatas[start:end],
        )

    logger.info("Ingested %d chunks from '%s'", len(chunks), deck_name)
    return len(chunks)

# --- PDF/Book Ingestion ---------------------------------------------------

def ingest_book(filepath: str, force: bool = False) -> int:
    """Ingest a PDF book into the marketing_knowledge collection."""
    book_name = os.path.splitext(os.path.basename(filepath))[0]
    
    client = chromadb.PersistentClient(path=CHROMA_DB_PATH)
    collection = client.get_or_create_collection(
        name="marketing_knowledge",
        metadata={"hnsw:space": "cosine"},
        embedding_function=get_openai_ef()
    )

    if not force and is_deck_already_ingested(collection, book_name):
        logger.info("Skipping '%s' -- already ingested.", book_name)
        return 0

    if force:
        try:
            old = collection.get(where={"source": book_name})
            if old["ids"]:
                collection.delete(ids=old["ids"])
                logger.info("Deleted %d old chunks for '%s'", len(old["ids"]), book_name)
        except Exception:
            pass

    chunker = PDFChunker(max_chunk_size=1500, chunk_overlap=200)
    logger.info("Chunking PDF '%s'...", filepath)
    chunks = chunker.chunk_from_file(filepath)

    if not chunks:
        logger.warning("No chunks extracted from '%s'", filepath)
        return 0

    logger.info("%d chunks created from PDF", len(chunks))

    ids = []
    metadatas = []
    documents = [chunk["content"] for chunk in chunks]

    for i, chunk in enumerate(chunks):
        raw = f"{book_name}::page_{chunk['metadata']['page_number']}::chunk_{i}"
        ids.append(hashlib.md5(raw.encode()).hexdigest())
        metadatas.append({
            "source": chunk["metadata"]["source"],
            "slide_number": chunk["metadata"]["slide_number"],
            "header_title": chunk["metadata"]["header_title"],
            "has_speaker_notes": False,
            "header_path": chunk["metadata"]["header_path"],
            "type": "textbook",
        })

    logger.info("Embedding + storing in ChromaDB (marketing_knowledge)...")
    for start in range(0, len(ids), BATCH_SIZE):
        end = start + BATCH_SIZE
        collection.add(
            ids=ids[start:end],
            documents=documents[start:end],
            metadatas=metadatas[start:end],
        )

    logger.info("Ingested %d chunks from '%s'", len(chunks), book_name)
    return len(chunks)


# --- Batch Ingest ---------------------------------------------------------
def ingest_all_decks(
    folder: str = DECKS_FOLDER,
    force: bool = False
) -> Dict[str, int]:
    chunker = get_chunker()
    _, collection = get_chroma_collection()

    results = {}
    pptx_files = [f for f in os.listdir(folder) if f.endswith(".pptx")]

    if not pptx_files:
        logger.warning("No .pptx files found in '%s'", folder)
        return results

    logger.info("Found %d deck(s) in '%s'", len(pptx_files), folder)

    for filename in pptx_files:
        filepath = os.path.join(folder, filename)
        try:
            count = ingest_deck(filepath, chunker, collection, force=force)
            results[filename] = count
        except Exception as e:
            logger.error("Failed to ingest '%s': %s", filename, e)
            results[filename] = -1

    total = sum(v for v in results.values() if v > 0)
    logger.info("Ingestion Summary: %d total chunks from %d deck(s)", total, len(results))
    for name, count in results.items():
        status = f"{count} chunks" if count >= 0 else "FAILED"
        logger.info("  %s: %s", name, status)

    return results


# --- Stats Helper ---------------------------------------------------------
def get_collection_stats() -> Dict:
    client = chromadb.PersistentClient(path=CHROMA_DB_PATH)
    
    pitch_collection = client.get_or_create_collection(
        name=COLLECTION_NAME,
        metadata={"hnsw:space": "cosine"},
        embedding_function=get_openai_ef()
    )
    pitch_count = pitch_collection.count()
    pitch_sources = set()
    if pitch_count > 0:
        all_data = pitch_collection.get(include=["metadatas"])
        pitch_sources = set(m["source"] for m in all_data["metadatas"])

    knowledge_collection = client.get_or_create_collection(
        name="marketing_knowledge",
        metadata={"hnsw:space": "cosine"},
        embedding_function=get_openai_ef()
    )
    knowledge_count = knowledge_collection.count()
    knowledge_sources = set()
    if knowledge_count > 0:
        all_data = knowledge_collection.get(include=["metadatas"])
        knowledge_sources = set(m["source"] for m in all_data["metadatas"])

    return {
        "pitch_chunks": pitch_count,
        "pitch_decks": len(pitch_sources),
        "pitch_names": list(pitch_sources),
        "knowledge_chunks": knowledge_count,
        "knowledge_books": len(knowledge_sources),
        "knowledge_names": list(knowledge_sources),
    }


# --- CLI Entry Point ------------------------------------------------------
if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Ingest PPTX decks or PDF books into ChromaDB")
    parser.add_argument("--file", type=str, help="Path to a single .pptx file")
    parser.add_argument("--pdf", type=str, help="Path to a PDF book")
    parser.add_argument("--folder", type=str, default=DECKS_FOLDER, help="Folder of .pptx files")
    parser.add_argument("--force", action="store_true", help="Re-ingest even if already exists")
    parser.add_argument("--stats", action="store_true", help="Show collection stats")

    args = parser.parse_args()

    if args.stats:
        stats = get_collection_stats()
        print("\nPitch Deck Collection:")
        print(f"  Total chunks: {stats['pitch_chunks']}")
        print(f"  Total decks:  {stats['pitch_decks']}")
        print(f"  Decks: {', '.join(stats['pitch_names']) if stats['pitch_names'] else 'None'}")
        print("\nMarketing Knowledge Collection:")
        print(f"  Total chunks: {stats['knowledge_chunks']}")
        print(f"  Total books:  {stats['knowledge_books']}")
        print(f"  Books: {', '.join(stats['knowledge_names']) if stats['knowledge_names'] else 'None'}")
        print(f"\nGrand Total: {stats['pitch_chunks'] + stats['knowledge_chunks']} chunks")







        
       