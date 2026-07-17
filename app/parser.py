import re
import pdfplumber
from typing import List, Dict, Any
from .models import DocumentNode

class HierarchicalPDFParser:
    """State-Machine processing raw text arrays into nested structural trees"""
    
    # Matches patterns like 1. Device Overview, 2.1 General, 2.1.1.1 Battery
    HEADING_PATTERN = re.compile(r"^(\d+(?:\.\d+)*)\s+(.*)$")

    @classmethod
    def parse(cls, pdf_path: str, version: int) -> List[Dict[str, Any]]:
        extracted_text = []
        with pdfplumber.open(pdf_path) as pdf:
            for page in pdf.pages:
                text = page.extract_text()
                if text:
                    extracted_text.extend(text.split("\n"))

        nodes: List[Dict[str, Any]] = []
        current_node = None
        
        for line in extracted_text:
            line = line.strip()
            if not line:
                continue
                
            match = cls.HEADING_PATTERN.match(line)
            if match:
                section_num, heading_title = match.groups()
                level = len(section_num.split("."))
                
                if current_node:
                    current_node["content_hash"] = DocumentNode.generate_hash(current_node["body_text"])
                    nodes.append(current_node)
                
                # Create distinct node constraints to isolate structural anomalies
                slug = re.sub(r"\W+", "_", f"{section_num}_{heading_title}").lower()
                current_node = {
                    "id": f"v{version}_{slug}",
                    "logical_id": slug,
                    "version": version,
                    "heading": f"{section_num} {heading_title}",
                    "level": level,
                    "body_text": "",
                    "parent_num_path": section_num.split(".")[:-1]
                }
            else:
                if current_node:
                    current_node["body_text"] += ("\n" + line if current_node["body_text"] else line)
                    
        if current_node:
            current_node["content_hash"] = DocumentNode.generate_hash(current_node["body_text"])
            nodes.append(current_node)
            
        return cls._resolve_tree_relationships(nodes)

    @staticmethod
    def _resolve_tree_relationships(nodes: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        # Map out historical hierarchy indexes
        path_map = {}
        for n in nodes:
            sec_num = n["heading"].split()[0]
            path_map[sec_num] = n["id"]
            
            # Identify parents by safely analyzing heading levels
            parts = sec_num.split(".")
            if len(parts) > 1:
                parent_num = ".".join(parts[:-1])
                n["parent_id"] = path_map.get(parent_num)
            else:
                n["parent_id"] = None
            del n["parent_num_path"]
        return nodes