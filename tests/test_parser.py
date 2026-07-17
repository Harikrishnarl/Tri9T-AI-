import pytest
from app.parser import HierarchicalPDFParser

def test_hierarchical_depth_resolution():
    """Validates multi-level heading isolation paths"""
    mock_stream = [
        "2. Physical and Electrical Specifications",
        "Parameter | Value",
        "2.1 General Specifications",
        "Measurement method | Oscillometric",
        "2.1.1.1 Battery Life Under Typical Use",
        "Under typical use 250 cycles."
    ]
    
    # Process text arrays down the stack using internal state parameters
    nodes = HierarchicalPDFParser._resolve_tree_relationships([
        {"id": "v1_2", "heading": "2. Physical and Electrical Specifications", "body_text": "Parameter | Value", "content_hash": "1"},
        {"id": "v1_2_1", "heading": "2.1 General Specifications", "body_text": "Measurement method", "content_hash": "2"},
        {"id": "v1_2_1_1_1", "heading": "2.1.1.1 Battery Life Under Typical Use", "body_text": "250 cycles", "content_hash": "3"}
    ])
    
    assert nodes[1]["parent_id"] == "v1_2"
    assert nodes[2]["parent_id"] == "v1_2_1"

def test_duplicate_heading_isolation():
    """Verifies different structural nodes remain isolated during generation"""
    nodes = HierarchicalPDFParser._resolve_tree_relationships([
        {"id": "v1_4_2_errors", "heading": "4.2 Error Codes", "body_text": "E1, E2", "content_hash": "x"},
        {"id": "v1_7_1_errors", "heading": "7.1 Error Codes", "body_text": "If a code from 4.2 appears", "content_hash": "y"}
    ])
    assert nodes[0]["id"] != nodes[1]["id"]
    assert nodes[0]["parent_id"] is None