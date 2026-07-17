from pydantic import BaseModel, Field
from typing import List, Optional, Dict
from datetime import datetime

class QATestCaseItem(BaseModel):
    test_case_id: str = Field(..., description="Unique alphanumeric identifier (e.g., TC-001)")
    requirement_reference: str = Field(..., description="Specific heading or numerical target clause")
    title: str = Field(..., description="Actionable summary of test objective")
    steps: List[str] = Field(..., min_items=1, description="Sequential actions required execution")
    expected_result: str = Field(..., description="Precise systemic outcome validation point")

class LLMStructuredOutput(BaseModel):
    test_cases: List[QATestCaseItem] = Field(..., description="List of generated QA validation test cases")

class SelectionCreate(BaseModel):
    name: str
    document_version: int
    node_ids: List[str]

class NodeDiffSummary(BaseModel):
    node_id: str
    heading: str
    has_changed: bool
    diff: Dict[str, Optional[str]]