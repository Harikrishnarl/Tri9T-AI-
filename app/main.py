import os
import uuid
import re
from fastapi import FastAPI, Depends, HTTPException, status
from sqlalchemy.orm import Session
from typing import List
from pydantic import BaseModel

from .models import init_db, SessionLocal, DocumentNode, Selection, TestGenerationStore
from .schemas import SelectionCreate, NodeDiffSummary
from .parser import HierarchicalPDFParser
from .llm import generate_test_cases_for_selection 

app = FastAPI(
    title="Regulated Medical Hardware QA Architecture Engine", 
    version="2.0.0"
)

# Initialize database storage on startup
init_db()

# Dependency to get db session
def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

# ==========================================
# Pydantic Schema for Tree Structure
# ==========================================
class DocumentNodeResponse(BaseModel):
    id: str
    heading: str
    body_text: str
    parent_id: str | None
    version: int
    logical_id: str
    children: List["DocumentNodeResponse"] = []

    class Config:
        from_attributes = True

# ==========================================
# HELPER: Runtime Tree Structure Resolver
# ==========================================
# def resolve_hierarchical_parent_ids(parsed_nodes: List[dict]) -> List[dict]:
#     """
#     Inspects heading numbering prefixes (e.g., '2.1.1.1') to calculate
#     and assign the correct target parent_id for each node dynamically.
#     """
#     # Extract the clean prefix path (e.g., "2.1.1" out of "2.1.1.1")
#     def get_prefix(heading_str: str) -> str | None:
#         match = re.match(r"^([\d.]+)", heading_str.strip())
#         if not match:
#             return None
#         parts = match.group(1).rstrip('.').split('.')
#         if len(parts) <= 1:
#             return None # Top level clause
#         return ".".join(parts[:-1])

#     # Map prefixes to node IDs for quick referencing
#     prefix_to_id = {}
#     for node in parsed_nodes:
#         match = re.match(r"^([\d.]+)", node["heading"].strip())
#         if match:
#             clean_prefix = match.group(1).rstrip('.')
#             prefix_to_id[clean_prefix] = node["id"]

#     # Assign parent relationships based on structural depth
#     for node in parsed_nodes:
#         parent_prefix = get_prefix(node["heading"])
#         if parent_prefix and parent_prefix in prefix_to_id:
#             node["parent_id"] = prefix_to_id[parent_prefix]
#         else:
#             node["parent_id"] = None

#     return parsed_nodes
def resolve_hierarchical_parent_ids(parsed_nodes: List[dict]) -> List[dict]:
    """
    Inspects heading numbering prefixes to calculate and assign the closest
    matching target parent_id for each node dynamically by walking up the prefix chain.
    """
    # Map prefixes to node IDs for quick referencing
    prefix_to_id = {}
    for node in parsed_nodes:
        match = re.match(r"^([\d.]+)", node["heading"].strip())
        if match:
            clean_prefix = match.group(1).rstrip('.')
            prefix_to_id[clean_prefix] = node["id"]

    # Assign parent relationships by climbing up the numbering chain
    for node in parsed_nodes:
        match = re.match(r"^([\d.]+)", node["heading"].strip())
        if not match:
            node["parent_id"] = None
            continue

        parts = match.group(1).rstrip('.').split('.')
        parent_id = None
        
        # Walk backwards up the prefix depth (e.g., 2.1.1.1 -> 2.1.1 -> 2.1 -> 2)
        # to find the closest ancestor node that actually exists in the document
        for i in range(len(parts) - 1, 0, -1):
            potential_parent_prefix = ".".join(parts[:i])
            if potential_parent_prefix in prefix_to_id:
                parent_id = prefix_to_id[potential_parent_prefix]
                break # Found the nearest existing parent

        node["parent_id"] = parent_id

    return parsed_nodes
# ==========================================
# 1. DOCUMENT INGESTION ENDPOINT
# ==========================================
@app.post("/api/v1/documents/ingest", status_code=status.HTTP_201_CREATED)
def ingest_document(file_path: str, version: int, db: Session = Depends(get_db)):
    """Parses a local PDF and ingests its structured hierarchy into the database."""
    if not os.path.exists(file_path):
        raise HTTPException(status_code=404, detail=f"Target source file not found at local path: {file_path}")
    
    try:
        raw_nodes = HierarchicalPDFParser.parse(file_path, version)
        
        # Structure the flat extraction elements into hierarchical parent/child tree layouts
        parsed_nodes = resolve_hierarchical_parent_ids(raw_nodes)
        
        for node_data in parsed_nodes:
            # Prevent schema collisions by clearing out existing nodes before saving new ones
            existing = db.query(DocumentNode).filter(DocumentNode.id == node_data["id"]).first()
            if existing:
                continue
            db.add(DocumentNode(**node_data))
        db.commit()
        return {"status": "success", "nodes_ingested": len(parsed_nodes), "document_version": version}
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Internal pipeline failure parsing standard: {str(e)}")

# ==========================================
# 2. BROWSE & DIFF ENDPOINTS
# ==========================================
@app.get("/api/v1/documents/tree", response_model=List[DocumentNodeResponse])
def get_versioned_document_tree(version: int = 1, db: Session = Depends(get_db)):
    """Retrieves document nodes for a specific version and dynamically builds a nested tree layout."""
    all_nodes = db.query(DocumentNode).filter(DocumentNode.version == version).all()
    
    # 1. Create a dictionary layout mapping all nodes by their IDs
    node_map = {
        node.id: DocumentNodeResponse(
            id=node.id,
            heading=node.heading,
            body_text=node.body_text,
            parent_id=node.parent_id,
            version=node.version,
            logical_id=node.logical_id,
            children=[]
        ) for node in all_nodes
    }
    
    # 2. Construct the nested children relationships 
    root_nodes = []
    for node in all_nodes:
        mapped_node = node_map[node.id]
        if node.parent_id and node.parent_id in node_map:
            node_map[node.parent_id].children.append(mapped_node)
        else:
            root_nodes.append(mapped_node)
            
    return root_nodes

@app.get("/api/v1/nodes/{node_id}/diff", response_model=NodeDiffSummary)
def get_node_diff(node_id: str, compare_to: int = 2, db: Session = Depends(get_db)):
    """Returns whether a specific node changed across versions along with a light text diff."""
    source_node = db.query(DocumentNode).filter(DocumentNode.id == node_id).first()
    if not source_node:
        raise HTTPException(status_code=404, detail="Target node record not discovered")

    comparison_node = db.query(DocumentNode).filter(
        DocumentNode.logical_id == source_node.logical_id,
        DocumentNode.version == compare_to
    ).first()

    has_changed = True
    v2_text = None

    if comparison_node:
        has_changed = source_node.content_hash != comparison_node.content_hash
        v2_text = comparison_node.body_text
    
    return {
        "node_id": node_id,
        "heading": source_node.heading,
        "has_changed": has_changed,
        "diff": {
            "version_1": source_node.body_text,
            "version_2": v2_text
        }
    }

# ==========================================
# 3. SELECTION ENDPOINTS
# ==========================================
@app.post("/api/v1/selections", status_code=status.HTTP_201_CREATED)
def create_version_pinned_selection(payload: SelectionCreate, db: Session = Depends(get_db)):
    """Pins a specific selection of requirements to a locked version context."""
    nodes = db.query(DocumentNode).filter(
        DocumentNode.id.in_(payload.node_ids), 
        DocumentNode.version == payload.document_version
    ).all()
    
    if len(nodes) != len(payload.node_ids):
        raise HTTPException(status_code=400, detail="One or more target node entities do not match the specified version parameter")

    selection_id = f"sel_{uuid.uuid4().hex[:8]}"
    new_selection = Selection(id=selection_id, name=payload.name, document_version=payload.document_version)
    new_selection.nodes = nodes
    
    db.add(new_selection)
    db.commit()
    return {"selection_id": selection_id, "status": "pinned"}

# ==========================================
# 4. LLM TEST GENERATION ENDPOINT
# ==========================================
@app.post("/api/v1/selections/{selection_id}/generate-tests", status_code=status.HTTP_201_CREATED)
def trigger_test_generation(selection_id: str, db: Session = Depends(get_db)):
    """Reconstructs selected text and prompts the Gemini LLM to generate structured QA test cases."""
    return generate_test_cases_for_selection(selection_id, db)

# ==========================================
# 5. RETRIEVAL & STALENESS CHECK ENDPOINT
# ==========================================
@app.get("/api/v1/test-cases")
def retrieve_test_cases(selection_id: str, db: Session = Depends(get_db)):
    """Retrieves generated test cases and dynamically flags if changes occurred in v2."""
    selection = db.query(Selection).filter(Selection.id == selection_id).first()
    if not selection:
        raise HTTPException(status_code=404, detail="Selection set not located")

    generation = db.query(TestGenerationStore).filter(TestGenerationStore.selection_id == selection_id).first()
    if not generation:
        raise HTTPException(status_code=404, detail="No generated tests match the criteria for this selection identifier")

    output_cases = []
    is_entire_suite_stale = False

    # Perform runtime change-detection to find updates across versions
    for case in generation.test_cases.get("test_cases", []):
        ref = case.get("requirement_reference")
        # Find the matching node using the section number prefix
        matched_node = db.query(DocumentNode).filter(
            DocumentNode.version == selection.document_version,
            DocumentNode.heading.like(f"{ref}%")
        ).first()

        node_stale = False
        reason = "VALID"

        if matched_node:
            latest_node = db.query(DocumentNode).order_by(DocumentNode.version.desc()).filter(
                DocumentNode.logical_id == matched_node.logical_id
            ).first()
            
            if latest_node and latest_node.content_hash != matched_node.content_hash:
                node_stale = True
                is_entire_suite_stale = True
                reason = "STALE: Underlying technical text updated in newer manual versions"

        output_cases.append({
            "test_case_id": case.get("test_case_id"),
            "requirement_reference": ref,
            "title": case.get("title"),
            "node_staleness": {
                "node_id": matched_node.id if matched_node else "unknown",
                "changed_in_latest": node_stale,
                "status": reason
            },
            "data": {
                "steps": case.get("steps"),
                "expected_result": case.get("expected_result")
            }
        })

    return {
        "selection_id": selection_id,
        "source_document_version": selection.document_version,
        "is_stale": is_entire_suite_stale,
        "test_cases": output_cases
    }