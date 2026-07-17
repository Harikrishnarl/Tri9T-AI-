import hashlib
from datetime import datetime
from sqlalchemy import create_engine, Column, Integer, String, Text, ForeignKey, Table, DateTime, JSON
from sqlalchemy.orm import declarative_base, relationship, sessionmaker

DATABASE_URL = "sqlite:///./medical_spec.db"
Base = declarative_base()

# Many-to-Many junction matching version-pinned node selections
selection_node_association = Table(
    "selection_node",
    Base.metadata,
    Column("selection_id", String, ForeignKey("selections.id", ondelete="CASCADE"), primary_key=True),
    Column("node_id", String, ForeignKey("document_nodes.id", ondelete="CASCADE"), primary_key=True)
)

class DocumentNode(Base):
    __tablename__ = "document_nodes"

    id = Column(String, primary_key=True)  # Format: "v{version}_{heading_slug}"
    logical_id = Column(String, index=True) # Unifies matching nodes across updates
    version = Column(Integer, nullable=False, index=True)
    heading = Column(String, nullable=False)
    level = Column(Integer, nullable=False)
    body_text = Column(Text, default="")
    content_hash = Column(String, nullable=False)
    parent_id = Column(String, ForeignKey("document_nodes.id"), nullable=True)

    parent = relationship("DocumentNode", remote_side=[id], backref="children")

    @staticmethod
    def generate_hash(text: str) -> str:
        return hashlib.sha256((text or "").strip().encode("utf-8")).hexdigest()

class Selection(Base):
    __tablename__ = "selections"

    id = Column(String, primary_key=True)
    name = Column(String, nullable=False)
    document_version = Column(Integer, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)

    nodes = relationship("DocumentNode", secondary=selection_node_association)

class TestGenerationStore(Base):
    """Fallback high-speed embedded NoSQL document architecture within SQLite"""
    __tablename__ = "llm_generations"

    id = Column(String, primary_key=True)
    selection_id = Column(String, ForeignKey("selections.id", ondelete="CASCADE"), nullable=False)
    generated_at = Column(DateTime, default=datetime.utcnow)
    
    # Stores raw payload maps linking static text snapshots to AI execution models
    source_snapshot = Column(JSON, nullable=False) 
    test_cases = Column(JSON, nullable=False)

engine = create_engine(DATABASE_URL, connect_args={"check_same_thread": False})
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

def init_db():
    Base.metadata.create_all(bind=engine)