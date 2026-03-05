from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List, Optional


@dataclass
class ParseSummary:
    file_path: str
    file_size: int
    file_type: str
    instruction_count: int
    function_count: int
    string_count: int
    valid_instruction_ratio: float
    analysis_confidence: float
    warnings: List[str]

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class APICallSite:
    offset: int
    opcode: int
    call_type: str
    target_id: Optional[int]
    target_name: Optional[str]

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class APICallEvent:
    step: int
    offset: int
    opcode: int
    api_id: int
    api_name: str
    args_snapshot: List[int]
    implemented: bool
    error: Optional[str]
    args_pretty: List[str] = field(default_factory=list)
    inferred_strings: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)
