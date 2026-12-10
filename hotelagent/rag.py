"""RAG: each description, policy and review is a chunk in ChromaDB with a citation id."""
import hashlib, math, re
import chromadb
from . import config

DIM = 512


def _hash_embed(text):
    """Offline embedding: hashed bag of words. Matches shared words, not meaning."""
    vec = [0.0] * DIM
    for word in re.findall(r"[a-z]+", text.lower()):
        word = word.rstrip("s")
        vec[int(hashlib.md5(word.encode()).hexdigest(), 16) % DIM] += 1.0
    norm = math.sqrt(sum(v * v for v in vec)) or 1.0
    return [v / norm for v in vec]


def embed(texts):
    if config.get("GEMINI_API_KEY"):
        try:
            from google import genai
            client = genai.Client(api_key=config.get("GEMINI_API_KEY"), http_options={"timeout": 30000})
            result = client.models.embed_content(model="gemini-embedding-001", contents=texts)
            return [e.values for e in result.embeddings], "gemini"
        except Exception:
            pass
    return [_hash_embed(t) for t in texts], "hash"


class Index:
    def __init__(self, hotel):
        chunks = [("desc", hotel["description"]), ("policy", hotel["policy"])]
        chunks += [(f"review{i+1}", r) for i, r in enumerate(hotel["reviews"])]
        chunks = [(k, t) for k, t in chunks if t]
        self.empty = not chunks
        if self.empty:
            return
        vectors, self.kind = embed([t for _, t in chunks])
        client = chromadb.EphemeralClient()
        name = f"h-{hotel['id']}-{self.kind}-" + hashlib.md5(str(chunks).encode()).hexdigest()[:8]
        self.col = client.get_or_create_collection(name, metadata={"hnsw:space": "cosine"})
        self.col.upsert(ids=[f"{hotel['name']}#{k}" for k, _ in chunks],
                        documents=[t for _, t in chunks], embeddings=vectors)

    def search(self, query, k=3):
        if self.empty:
            return []
        vector, kind = embed([query])
        if kind != self.kind:
            return []
        res = self.col.query(query_embeddings=vector, n_results=min(k, self.col.count()))
        limit = 0.45 if kind == "gemini" else 0.92  # drop weak matches
        return [{"ref": i, "text": d, "distance": round(s, 3)}
                for i, d, s in zip(res["ids"][0], res["documents"][0], res["distances"][0]) if s <= limit]
