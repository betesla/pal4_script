import io
from contextlib import redirect_stdout
from typing import Any, Dict

from .csb_parser import CSBParser

from .functions import build_function_index
from .models import ParseSummary


def parse_file(file_path: str) -> Dict[str, Any]:
    parser = CSBParser()
    with redirect_stdout(io.StringIO()):
        result = parser.parse_file(file_path)
    warnings = []
    if result.info_file_analysis and not result.info_file_analysis.is_valid:
        warnings.append(result.info_file_analysis.error_message or "invalid_info_file")
    summary = ParseSummary(
        file_path=result.file_path,
        file_size=result.file_size,
        file_type=result.file_type.value if hasattr(result.file_type, "value") else str(result.file_type),
        instruction_count=len(result.instructions),
        function_count=len(result.functions),
        string_count=len(result.strings) + (
            len(result.info_file_analysis.strings)
            if result.info_file_analysis and result.info_file_analysis.is_valid
            else 0
        ),
        valid_instruction_ratio=result.valid_instruction_ratio,
        analysis_confidence=result.analysis_confidence,
        warnings=warnings,
    )
    return {
        "result": result,
        "summary": summary,
        "functions": build_function_index(result),
    }
