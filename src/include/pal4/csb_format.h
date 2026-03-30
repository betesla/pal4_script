#pragma once

#include <cstddef>
#include <cstdint>
#include <filesystem>
#include <string>
#include <vector>

namespace pal4::csb {

struct FunctionInfo {
    std::uint32_t function_id = 0;
    std::string name;
    std::uint32_t offset = 0;
    std::uint32_t entry_hint = 0;
    std::uint32_t entry_offset = 0;
    std::uint32_t bytecode_compact_size = 0;
};

std::uint16_t read_u16(const std::vector<std::uint8_t>& data, std::size_t off);
std::uint32_t read_u32(const std::vector<std::uint8_t>& data, std::size_t off);
std::int32_t read_i32(const std::vector<std::uint8_t>& data, std::size_t off);
bool read_file_bytes(const std::filesystem::path& path, std::vector<std::uint8_t>& out);
std::string decode_ansi_to_utf8(const std::vector<std::uint8_t>& bytes);

int opcode_len(std::uint8_t op, const std::vector<std::uint8_t>& data, std::size_t off);
int vm_opcode_len(std::uint8_t opcode);

struct CsbLayoutInfo {
    struct BlockInfo {
        std::string name;
        std::size_t start = 0;
        std::size_t end = 0;
        std::uint32_t count = 0;
    };

    struct ComplexRecordInfo {
        std::size_t offset = 0;
        std::string name;
        std::size_t bytecode_compact_offset = 0;
        std::uint32_t bytecode_compact_size = 0;
        std::uint32_t field_38_value = 0;
        std::uint32_t typeinfo_count = 0;
        std::string primary_type_summary;
        std::vector<std::string> extra_type_summaries;
        std::uint32_t bytecode_vm_bytes = 0;
        std::uint32_t pair_count = 0;
        std::uint32_t tail_count = 0;
    };

    bool ok = false;
    std::string error;
    std::uint32_t header_size_minus_4 = 0;
    std::uint32_t header_word_1 = 0;
    std::uint32_t section_method_count = 0;
    std::uint32_t section_string_lookup_count = 0;
    std::uint32_t section_simple_type_count = 0;
    std::uint32_t section_reference_pool_count = 0;
    std::uint32_t section_complex_func_count = 0;
    std::uint32_t section_blob_count = 0;
    std::uint32_t section_module_count = 0;
    std::uint32_t total_typeinfo_count = 0;
    std::uint32_t total_typeinfo_complex_branch_count = 0;
    std::uint32_t total_typeinfo_basic_branch_count = 0;
    std::uint32_t total_typeinfo_array_basic_count = 0;
    std::uint32_t total_typeinfo_optional_wrapper_count = 0;
    std::uint32_t total_typeinfo_reference_flag_count = 0;
    std::uint32_t total_typeinfo_basic_string_lookup_count = 0;
    std::uint32_t total_string_reads = 0;
    std::uint32_t total_simple_type_records = 0;
    std::uint32_t total_complex_records = 0;
    std::uint64_t total_bytecode_vm_bytes = 0;
    std::uint64_t total_bytecode_compact_bytes = 0;
    std::uint64_t total_bytecode_instruction_count = 0;
    std::size_t parse_end_offset = 0;
    std::size_t file_size = 0;
    std::size_t trailing_bytes = 0;
    std::size_t debug_first_complex_start = 0;
    std::size_t debug_first_complex_type_end = 0;
    std::size_t debug_first_complex_bytecode_len_off = 0;
    std::uint32_t debug_first_complex_bytecode_len = 0;
    std::vector<BlockInfo> blocks;
    std::vector<std::string> method_names;
    std::vector<std::string> string_identifiers;
    std::vector<std::string> simple_type_names;
    std::vector<ComplexRecordInfo> complex_records;
    std::vector<std::uint32_t> blob_sizes;
    std::vector<std::uint32_t> module_tail_values;
};

struct InfoStringEntry {
    std::uint16_t index = 0;
    std::uint16_t tag = 0;
    std::string value;
};

struct InfoStringTable {
    bool ok = false;
    std::string error;
    std::uint32_t declared_count = 0;
    std::vector<InfoStringEntry> entries;
};

CsbLayoutInfo probe_csb_layout(const std::vector<std::uint8_t>& data);
InfoStringTable parse_info_string_table(const std::filesystem::path& csb_path);
std::vector<FunctionInfo> parse_function_table(const std::vector<std::uint8_t>& data);
std::vector<std::string> parse_csb_string_table(const std::vector<std::uint8_t>& data);

}  // namespace pal4::csb
