from pathlib import Path
from langchain_community.document_loaders import PyPDFLoader
from langchain_text_splitters import RecursiveCharacterTextSplitter
from langchain_huggingface.embeddings import HuggingFaceEmbeddings
from langchain_chroma import Chroma

DATA_FOLDER = Path(__file__).parent / "DATA"
CHROMA_DB_PATH = Path(__file__).resolve().parents[2] / "chroma_db"
COLLECTION_NAME = "ICU_RAG"

all_docs = []
for pdf_file in DATA_FOLDER.glob("*.pdf"):
    print(f"loading.....{pdf_file.name}")
    loader = PyPDFLoader(str(pdf_file))
    docs = loader.load()

    for d in docs:
        d.metadata["source"] = pdf_file.name
    all_docs.extend(docs)

print(f"Total pages loaded : {len(all_docs)}")

# print(docs[0])

text_splitter = RecursiveCharacterTextSplitter(
    chunk_size=1000,
    chunk_overlap=200
)


chunks = text_splitter.split_documents(all_docs)
print(f"Total Chunks created {len(chunks)}")

if not chunks:
    raise SystemExit(f"No PDF text found to index in {DATA_FOLDER}")

embedding_model = HuggingFaceEmbeddings(
    model_name="sentence-transformers/all-MiniLM-L6-v2"
)

vector_store = Chroma(
    collection_name=COLLECTION_NAME,
    embedding_function=embedding_model,
    persist_directory=str(CHROMA_DB_PATH),
)
vector_store.reset_collection()
vector_store.add_documents(chunks)

print(f"Indexed {len(chunks)} chunks into local Chroma at {CHROMA_DB_PATH}")
