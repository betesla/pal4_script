#include "pal4/csb_format.h"

#include <algorithm>
#include <array>
#include <fstream>
#include <iomanip>
#include <set>
#include <sstream>
#include <string>
#include <utility>
#include <vector>

#ifdef _WIN32
#include <windows.h>
#endif

namespace pal4::csb {
namespace {

struct ReadCursor {
    const std::vector<std::uint8_t>& data;
    std::size_t off = 0;
    std::string error;

    bool read_u8(std::uint8_t& out) {
        if (off + 1 > data.size()) {
            error = "unexpected EOF while reading u8";
            return false;
        }
        out = data[off++];
        return true;
    }

    bool read_u32(std::uint32_t& out) {
        if (off + 4 > data.size()) {
            error = "unexpected EOF while reading u32";
            return false;
        }
        out = pal4::csb::read_u32(data, off);
        off += 4;
        return true;
    }

    bool skip(std::size_t n) {
        if (off + n > data.size()) {
            std::ostringstream oss;
            oss << "unexpected EOF while skipping bytes at 0x" << std::hex << off
                << " need=0x" << n << " remain=0x" << (data.size() - off);
            error = oss.str();
            return false;
        }
        off += n;
        return true;
    }
};

std::string bytes_to_hex(const std::vector<std::uint8_t>& bytes) {
    std::ostringstream oss;
    oss << "hex:";
    for (std::size_t i = 0; i < bytes.size(); ++i) {
        if (i) oss << ' ';
        oss << std::hex << std::uppercase << std::setw(2) << std::setfill('0')
            << static_cast<int>(bytes[i]);
    }
    return oss.str();
}

std::array<int, 0x7B> make_lengths() {
    std::array<int, 0x7B> lens{};
    lens.fill(1);
    for (int op : {0x00, 0x01, 0x04, 0x07, 0x08, 0x0D, 0x40, 0x5A, 0x6F, 0x70, 0x71, 0x76, 0x77}) {
        lens[op] = 3;
    }
    for (int op : {0x02, 0x0C, 0x0E, 0x0F, 0x10, 0x41, 0x5B, 0x5C, 0x5D, 0x5E, 0x5F, 0x60,
                   0x61, 0x62, 0x63, 0x64, 0x65, 0x66, 0x6A, 0x6E, 0x72, 0x78, 0x7A}) {
        lens[op] = 5;
    }
    for (int op : {0x42, 0x54, 0x6D}) {
        lens[op] = 9;
    }
    return lens;
}

bool csb_read_string(ReadCursor& c, CsbLayoutInfo& info, std::string* out_value = nullptr) {
    std::uint32_t n = 0;
    const std::size_t start = c.off;
    if (!c.read_u32(n)) return false;
    if (c.off + static_cast<std::size_t>(n) > c.data.size()) {
        std::ostringstream oss;
        oss << "csb_read_string failed at 0x" << std::hex << start << " len=0x" << n
            << " (unexpected EOF while reading payload)";
        c.error = oss.str();
        return false;
    }
    if (out_value) {
        std::vector<std::uint8_t> tmp(
            c.data.begin() + static_cast<std::ptrdiff_t>(c.off),
            c.data.begin() + static_cast<std::ptrdiff_t>(c.off + static_cast<std::size_t>(n)));
        *out_value = decode_ansi_to_utf8(tmp);
    }
    c.off += static_cast<std::size_t>(n);
    ++info.total_string_reads;
    return true;
}

bool csb_read_string_identifier_lookup(
    ReadCursor& c,
    CsbLayoutInfo& info,
    std::string* out_value = nullptr) {
    return csb_read_string(c, info, out_value);
}

std::string wrap_typeinfo_summary(
    std::string base,
    std::uint8_t has_optional_wrapper,
    std::uint8_t direct_const_flag,
    std::uint8_t optional_const_flag,
    std::uint8_t reference_flag) {
    if (has_optional_wrapper != 0) {
        if (optional_const_flag != 0) {
            base = "optional_const(" + base + ")";
        } else {
            base = "optional(" + base + ")";
        }
    }
    if (direct_const_flag != 0) {
        base = "const(" + base + ")";
    }
    if (reference_flag != 0) {
        base += "&";
    }
    return base;
}

std::string basic_type_summary(std::uint32_t basic_type, const std::string& lookup) {
    switch (basic_type) {
    case 5:
        if (!lookup.empty()) return "array<" + lookup + ">";
        return "array";
    case 60:
        return "bool";
    case 62:
        return "int";
    case 65:
        return "uint";
    case 68:
        return "float";
    case 69:
        return "void";
    case 81:
        return "bits";
    case 84:
        return "double";
    default: {
        std::ostringstream oss;
        oss << "basic#" << basic_type;
        if (!lookup.empty()) {
            oss << "{lookup=" << lookup << "}";
        }
        return oss.str();
    }
    }
}

bool csb_read_type_info(ReadCursor& c, CsbLayoutInfo& info, std::string* out_summary = nullptr, int depth = 0) {
    if (depth > 1024) {
        c.error = "typeinfo recursion too deep";
        return false;
    }

    std::uint8_t is_complex = 0;
    if (!c.read_u8(is_complex)) return false;
    ++info.total_typeinfo_count;

    // Both complex/basic branches carry the same 4 one-byte wrapper flags in stream order:
    // optional-wrapper, direct-const, optional-const, reference.
    struct WrapperFlags {
        std::uint8_t has_optional_wrapper = 0;
        std::uint8_t direct_const_flag = 0;
        std::uint8_t optional_const_flag = 0;
        std::uint8_t reference_flag = 0;
    };

    auto consume_wrapper_flags = [&](WrapperFlags& flags) -> bool {
        if (!c.read_u8(flags.has_optional_wrapper)) return false;
        if (!c.read_u8(flags.direct_const_flag)) return false;
        if (!c.read_u8(flags.optional_const_flag)) return false;
        if (!c.read_u8(flags.reference_flag)) return false;
        if (flags.has_optional_wrapper != 0) ++info.total_typeinfo_optional_wrapper_count;
        if (flags.reference_flag != 0) ++info.total_typeinfo_reference_flag_count;
        return true;
    };

    if (is_complex != 0) {
        ++info.total_typeinfo_complex_branch_count;
        WrapperFlags flags;
        if (!consume_wrapper_flags(flags)) return false;
        std::string inner_summary;
        if (!csb_read_type_info(c, info, &inner_summary, depth + 1)) return false;
        if (out_summary) {
            *out_summary = wrap_typeinfo_summary(
                "complex(" + inner_summary + ")",
                flags.has_optional_wrapper,
                flags.direct_const_flag,
                flags.optional_const_flag,
                flags.reference_flag);
        }
        return true;
    }

    ++info.total_typeinfo_basic_branch_count;
    std::uint32_t basic_type = 0;
    if (!c.read_u32(basic_type)) return false;
    if (basic_type == 5) ++info.total_typeinfo_array_basic_count;
    std::string lookup;
    if (!csb_read_string_identifier_lookup(c, info, &lookup)) return false;
    ++info.total_typeinfo_basic_string_lookup_count;
    WrapperFlags flags;
    if (!consume_wrapper_flags(flags)) return false;
    if (out_summary) {
        *out_summary = wrap_typeinfo_summary(
            basic_type_summary(basic_type, lookup),
            flags.has_optional_wrapper,
            flags.direct_const_flag,
            flags.optional_const_flag,
            flags.reference_flag);
    }
    return true;
}

bool csb_read_simple_data_type(ReadCursor& c, CsbLayoutInfo& info) {
    std::string name;
    if (!csb_read_string(c, info, &name)) return false;
    if (!csb_read_type_info(c, info)) return false;
    std::uint32_t v = 0;
    if (!c.read_u32(v)) return false;
    info.simple_type_names.push_back(name);
    ++info.total_simple_type_records;
    return true;
}

bool csb_read_method_info(ReadCursor& c, CsbLayoutInfo& info) {
    std::string name;
    if (!csb_read_string(c, info, &name)) return false;
    std::uint32_t method_id_or_flags = 0;
    if (!c.read_u32(method_id_or_flags)) return false;
    std::uint32_t param_count = 0;
    if (!c.read_u32(param_count)) return false;
    for (std::uint32_t i = 0; i < param_count; ++i) {
        if (!csb_read_simple_data_type(c, info)) return false;
    }
    info.method_names.push_back(name);
    return true;
}

bool csb_read_bytecode(ReadCursor& c, std::uint32_t vm_bytes, CsbLayoutInfo& info, std::uint32_t* out_compact_bytes = nullptr) {
    std::uint32_t remaining = vm_bytes;
    std::uint64_t compact = 0;
    std::uint64_t inst = 0;
    const std::size_t start = c.off;
    while (remaining > 0) {
        std::uint8_t op = 0;
        if (!c.read_u8(op)) return false;
        const int vm_len = vm_opcode_len(op);
        if (vm_len <= 0) {
            std::ostringstream oss;
            oss << "invalid opcode in bytecode block at 0x" << std::hex << c.off - 1
                << " op=0x" << static_cast<unsigned int>(op);
            c.error = oss.str();
            return false;
        }
        if (static_cast<std::uint32_t>(vm_len) > remaining) {
            std::ostringstream oss;
            oss << "bytecode vm length underflow at 0x" << std::hex << c.off - 1
                << " op=0x" << static_cast<unsigned int>(op)
                << " vm_len=0x" << vm_len << " remaining=0x" << remaining;
            c.error = oss.str();
            return false;
        }
        const int extra = vm_len - 4;
        if (extra > 0 && !c.skip(static_cast<std::size_t>(extra))) {
            std::ostringstream oss;
            oss << "bytecode extra skip failed block_start=0x" << std::hex << start
                << " at=0x" << (c.off - 1)
                << " op=0x" << static_cast<unsigned int>(op)
                << " vm_len=0x" << vm_len
                << " remaining=0x" << remaining
                << " (" << c.error << ")";
            c.error = oss.str();
            return false;
        }
        remaining -= static_cast<std::uint32_t>(vm_len);
        compact += static_cast<std::uint64_t>(1 + (extra > 0 ? extra : 0));
        ++inst;
    }
    info.total_bytecode_vm_bytes += vm_bytes;
    info.total_bytecode_compact_bytes += compact;
    info.total_bytecode_instruction_count += inst;
    if (out_compact_bytes) {
        *out_compact_bytes = static_cast<std::uint32_t>(compact);
    }
    return true;
}

bool csb_read_complex_data_type(ReadCursor& c, CsbLayoutInfo& info) {
    const std::size_t start = c.off;
    std::string complex_name;
    if (!csb_read_string(c, info, &complex_name)) return false;
    std::string primary_type_summary;
    if (!csb_read_type_info(c, info, &primary_type_summary)) return false;
    const std::size_t type_end = c.off;
    std::uint32_t typeinfo_count = 0;
    if (!c.read_u32(typeinfo_count)) return false;
    std::vector<std::string> extra_type_summaries;
    extra_type_summaries.reserve(typeinfo_count);
    for (std::uint32_t i = 0; i < typeinfo_count; ++i) {
        std::string type_summary;
        if (!csb_read_type_info(c, info, &type_summary)) return false;
        extra_type_summaries.push_back(std::move(type_summary));
    }
    std::uint32_t pre_bytecode_field_38 = 0;
    if (!c.read_u32(pre_bytecode_field_38)) return false;
    (void)pre_bytecode_field_38;
    std::uint32_t bytecode_vm_bytes = 0;
    const std::size_t bytecode_len_off = c.off;
    if (!c.read_u32(bytecode_vm_bytes)) return false;
    const std::size_t bytecode_compact_offset = c.off;
    std::uint32_t bytecode_compact_size = 0;
    if (info.total_complex_records == 0) {
        info.debug_first_complex_start = start;
        info.debug_first_complex_type_end = type_end;
        info.debug_first_complex_bytecode_len_off = bytecode_len_off;
        info.debug_first_complex_bytecode_len = bytecode_vm_bytes;
    }
    if (!csb_read_bytecode(c, bytecode_vm_bytes, info, &bytecode_compact_size)) {
        std::ostringstream oss;
        oss << "complex@0x" << std::hex << start
            << " bytecode_vm_bytes=0x" << bytecode_vm_bytes
            << " (" << c.error << ")";
        c.error = oss.str();
        return false;
    }
    std::uint32_t pair_count = 0;
    if (!c.read_u32(pair_count)) return false;
    for (std::uint32_t i = 0; i < pair_count; ++i) {
        std::string sid;
        if (!csb_read_string_identifier_lookup(c, info, &sid)) return false;
        info.string_identifiers.push_back(sid);
        std::uint32_t pair_v = 0;
        if (!c.read_u32(pair_v)) return false;
    }
    // Runtime execution paths use +0x70 to size extra stack slots before entering the bytecode.
    std::uint32_t stack_reserve_slot_count = 0;
    if (!c.read_u32(stack_reserve_slot_count)) return false;
    (void)stack_reserve_slot_count;
    {
        std::string sid;
        if (!csb_read_string_identifier_lookup(c, info, &sid)) return false;
        info.string_identifiers.push_back(sid);
    }
    std::uint32_t tail_count = 0;
    if (!c.read_u32(tail_count)) return false;
    for (std::uint32_t i = 0; i < tail_count; ++i) {
        std::uint32_t tail_v = 0;
        if (!c.read_u32(tail_v)) return false;
    }
    info.complex_records.push_back(CsbLayoutInfo::ComplexRecordInfo{
        start,
        complex_name,
        bytecode_compact_offset,
        bytecode_compact_size,
        pre_bytecode_field_38,
        typeinfo_count,
        primary_type_summary,
        std::move(extra_type_summaries),
        bytecode_vm_bytes,
        pair_count,
        tail_count});
    ++info.total_complex_records;
    return true;
}

bool csb_read_blob(ReadCursor& c, std::uint32_t* out_size = nullptr) {
    std::uint32_t n = 0;
    if (!c.read_u32(n)) return false;
    if (out_size) *out_size = n;
    return c.skip(static_cast<std::size_t>(n));
}

}  // namespace

std::uint16_t read_u16(const std::vector<std::uint8_t>& data, std::size_t off) {
    if (off + 2 > data.size()) return 0;
    return static_cast<std::uint16_t>(data[off] | (data[off + 1] << 8));
}

std::uint32_t read_u32(const std::vector<std::uint8_t>& data, std::size_t off) {
    if (off + 4 > data.size()) return 0;
    return static_cast<std::uint32_t>(data[off] | (data[off + 1] << 8) | (data[off + 2] << 16) | (data[off + 3] << 24));
}

std::int32_t read_i32(const std::vector<std::uint8_t>& data, std::size_t off) {
    return static_cast<std::int32_t>(read_u32(data, off));
}

bool read_file_bytes(const std::filesystem::path& path, std::vector<std::uint8_t>& out) {
    std::ifstream file(path, std::ios::binary);
    if (!file) return false;
    file.seekg(0, std::ios::end);
    const std::streamsize size = file.tellg();
    if (size < 0) return false;
    file.seekg(0, std::ios::beg);
    out.resize(static_cast<std::size_t>(size));
    if (size > 0) file.read(reinterpret_cast<char*>(out.data()), size);
    return true;
}

std::string decode_ansi_to_utf8(const std::vector<std::uint8_t>& bytes) {
    auto sanitize = [](const std::string& value) -> std::string {
        std::string out;
        out.reserve(value.size());
        for (unsigned char c : value) {
            if (c >= 0x20 || c == '\t' || c == '\r' || c == '\n') {
                out.push_back(static_cast<char>(c));
            }
        }
        return out;
    };

    if (bytes.empty()) return "";

    bool ascii = true;
    for (auto byte : bytes) {
        if (byte >= 0x80) {
            ascii = false;
            break;
        }
    }
    if (ascii) {
        return sanitize(std::string(reinterpret_cast<const char*>(bytes.data()), bytes.size()));
    }

#ifdef _WIN32
    const int wide_len = MultiByteToWideChar(
        936, 0, reinterpret_cast<const char*>(bytes.data()), static_cast<int>(bytes.size()), nullptr, 0);
    if (wide_len <= 0) return bytes_to_hex(bytes);

    std::wstring wide(static_cast<std::size_t>(wide_len), L'\0');
    if (MultiByteToWideChar(
            936, 0, reinterpret_cast<const char*>(bytes.data()), static_cast<int>(bytes.size()),
            wide.data(), wide_len) <= 0) {
        return bytes_to_hex(bytes);
    }

    const int utf8_len = WideCharToMultiByte(
        CP_UTF8, 0, wide.data(), wide_len, nullptr, 0, nullptr, nullptr);
    if (utf8_len <= 0) return bytes_to_hex(bytes);

    std::string utf8(static_cast<std::size_t>(utf8_len), '\0');
    if (WideCharToMultiByte(
            CP_UTF8, 0, wide.data(), wide_len, utf8.data(), utf8_len, nullptr, nullptr) <= 0) {
        return bytes_to_hex(bytes);
    }
    return sanitize(utf8);
#else
    return sanitize(bytes_to_hex(bytes));
#endif
}

int opcode_len(std::uint8_t op, const std::vector<std::uint8_t>& data, std::size_t off) {
    static const auto lens = make_lengths();
    (void)data;
    (void)off;
    if (op > 0x7A) return 1;
    return lens[op];
}

int vm_opcode_len(std::uint8_t op) {
    static constexpr std::array<std::uint8_t, 256> kVmLens = {
        6, 6, 8, 4, 6, 4, 4, 6, 6, 4, 4, 4, 8, 6, 8, 8,
        8, 4, 4, 4, 4, 4, 4, 4, 4, 4, 4, 4, 4, 4, 4, 4,
        4, 4, 4, 4, 4, 4, 4, 4, 4, 4, 4, 4, 4, 4, 4, 4,
        4, 4, 4, 4, 4, 4, 4, 4, 4, 4, 4, 4, 4, 4, 4, 4,
        6, 8, 12, 4, 4, 4, 4, 4, 4, 4, 4, 4, 4, 4, 4, 4,
        4, 4, 4, 4, 4, 4, 4, 4, 4, 4, 6, 8, 8, 8, 8, 8,
        8, 8, 8, 8, 8, 8, 8, 8, 8, 8, 8, 8, 4, 12, 8, 6,
        6, 6, 8, 4, 4, 4, 6, 6, 4, 4, 8, 0, 0, 0, 0, 0,
        0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
        0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
        0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
        0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
        0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
        0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
        0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
        0, 0, 0, 0, 0, 0, 6, 8, 4, 0, 0, 0, 0, 0, 0, 0};
    return static_cast<int>(kVmLens[op]);
}

CsbLayoutInfo probe_csb_layout(const std::vector<std::uint8_t>& data) {
    CsbLayoutInfo info;
    info.file_size = data.size();
    ReadCursor c{data, 0, {}};
    if (data.size() < 4) {
        info.error = "file too small (<4)";
        return info;
    }
    if (!c.read_u32(info.header_size_minus_4)) {
        info.error = c.error;
        return info;
    }
    c.off = 4;
    info.header_word_1 = (data.size() >= 8) ? read_u32(data, 4) : 0;

    auto read_count = [&](std::uint32_t& out) -> bool { return c.read_u32(out); };
    std::size_t block_start = c.off;
    if (!read_count(info.section_method_count)) goto fail;
    for (std::uint32_t i = 0; i < info.section_method_count; ++i) {
        if (!csb_read_method_info(c, info)) goto fail;
    }
    info.blocks.push_back({"method_infos", block_start, c.off, info.section_method_count});

    block_start = c.off;
    if (!read_count(info.section_string_lookup_count)) goto fail;
    for (std::uint32_t i = 0; i < info.section_string_lookup_count; ++i) {
        std::string sid;
        if (!csb_read_string_identifier_lookup(c, info, &sid)) goto fail;
        info.string_identifiers.push_back(sid);
    }
    info.blocks.push_back({"string_identifier_lookups", block_start, c.off, info.section_string_lookup_count});

    block_start = c.off;
    if (!read_count(info.section_simple_type_count)) goto fail;
    for (std::uint32_t i = 0; i < info.section_simple_type_count; ++i) {
        if (!csb_read_simple_data_type(c, info)) goto fail;
    }
    info.blocks.push_back({"simple_data_types", block_start, c.off, info.section_simple_type_count});

    block_start = c.off;
    if (!read_count(info.section_reference_pool_count)) goto fail;
    info.blocks.push_back({"reference_pool_count_only", block_start, c.off, info.section_reference_pool_count});

    block_start = c.off;
    if (!csb_read_complex_data_type(c, info)) goto fail;
    if (!csb_read_complex_data_type(c, info)) goto fail;
    info.blocks.push_back({"core_complex_records", block_start, c.off, 2});

    block_start = c.off;
    if (!read_count(info.section_complex_func_count)) goto fail;
    for (std::uint32_t i = 0; i < info.section_complex_func_count; ++i) {
        if (!csb_read_complex_data_type(c, info)) goto fail;
    }
    info.blocks.push_back({"complex_function_records", block_start, c.off, info.section_complex_func_count});

    block_start = c.off;
    if (!read_count(info.section_blob_count)) goto fail;
    for (std::uint32_t i = 0; i < info.section_blob_count; ++i) {
        std::uint32_t blob_size = 0;
        if (!csb_read_blob(c, &blob_size)) goto fail;
        info.blob_sizes.push_back(blob_size);
    }
    info.blocks.push_back({"blob_records", block_start, c.off, info.section_blob_count});

    block_start = c.off;
    if (!read_count(info.section_module_count)) goto fail;
    for (std::uint32_t i = 0; i < info.section_module_count; ++i) {
        if (!csb_read_complex_data_type(c, info)) goto fail;
        std::uint32_t module_tail = 0;
        if (!c.read_u32(module_tail)) goto fail;
        info.module_tail_values.push_back(module_tail);
    }
    info.blocks.push_back({"module_records", block_start, c.off, info.section_module_count});

    info.parse_end_offset = c.off;
    info.trailing_bytes = (c.off <= data.size()) ? (data.size() - c.off) : 0;
    info.ok = true;
    return info;

fail:
    info.error = c.error.empty() ? "parse failed" : c.error;
    info.parse_end_offset = c.off;
    info.trailing_bytes = (c.off <= data.size()) ? (data.size() - c.off) : 0;
    return info;
}

InfoStringTable parse_info_string_table(const std::filesystem::path& csb_path) {
    InfoStringTable table;
    std::filesystem::path info = csb_path;
    info.replace_extension(".info");
    std::vector<std::uint8_t> bytes;
    if (!read_file_bytes(info, bytes)) {
        table.error = "info file not found";
        return table;
    }
    const std::size_t n = bytes.size();
    const std::string stem = csb_path.stem().string();
    const std::size_t stem_len = stem.size();
    if (n < 4) {
        table.error = "info file too small";
        return table;
    }

    auto try_parse_at = [&](std::size_t count_off, InfoStringTable& out) -> bool {
        if (count_off + 4 > n) return false;
        InfoStringTable t;
        t.declared_count = read_u32(bytes, count_off);
        if (t.declared_count == 0 || t.declared_count > 65535u) return false;
        std::size_t off = count_off + 4;
        for (std::uint32_t i = 0; i < t.declared_count; ++i) {
            if (off + 4 > n) return false;
            InfoStringEntry e;
            e.index = read_u16(bytes, off);
            e.tag = read_u16(bytes, off + 2);
            off += 4;

            std::size_t name_end = n;
            if (i + 1 < t.declared_count) {
                const std::uint16_t next_idx = static_cast<std::uint16_t>(e.index + 1u);
                bool found_next = false;
                for (std::size_t p = off; p + 4 <= n; ++p) {
                    if (read_u16(bytes, p) == next_idx) {
                        name_end = p;
                        found_next = true;
                        break;
                    }
                }
                if (!found_next) return false;
            }

            if (name_end > off) {
                std::vector<std::uint8_t> tmp(
                    bytes.begin() + static_cast<std::ptrdiff_t>(off),
                    bytes.begin() + static_cast<std::ptrdiff_t>(name_end));
                e.value = decode_ansi_to_utf8(tmp);
            }
            off = name_end;
            t.entries.push_back(e);
        }
        out = std::move(t);
        return true;
    };

    std::vector<std::size_t> candidates;
    if (stem_len + 4 <= n) candidates.push_back(stem_len);
    const std::size_t scan_max = std::min<std::size_t>(32, n >= 4 ? (n - 4) : 0);
    for (std::size_t p = 0; p <= scan_max; ++p) {
        if (std::find(candidates.begin(), candidates.end(), p) == candidates.end()) {
            candidates.push_back(p);
        }
    }

    for (std::size_t p : candidates) {
        InfoStringTable parsed;
        if (try_parse_at(p, parsed)) {
            parsed.ok = true;
            table = std::move(parsed);
            return table;
        }
    }

    table.error = "failed to locate/parse info count header";
    return table;
}

std::vector<FunctionInfo> parse_function_table(const std::vector<std::uint8_t>& data) {
    std::vector<FunctionInfo> funcs;
    const CsbLayoutInfo layout = probe_csb_layout(data);
    if (!layout.ok) return funcs;

    const std::size_t first_function_record_index = 2;
    const std::size_t function_count = layout.section_complex_func_count;
    if (layout.complex_records.size() < first_function_record_index + function_count) {
        return funcs;
    }

    funcs.reserve(function_count);
    for (std::size_t i = 0; i < function_count; ++i) {
        const auto& record = layout.complex_records[first_function_record_index + i];
        FunctionInfo fi;
        fi.function_id = record.field_38_value;
        fi.name = record.name;
        fi.offset = static_cast<std::uint32_t>(record.offset);
        fi.entry_hint = record.bytecode_vm_bytes;
        fi.entry_offset = static_cast<std::uint32_t>(record.bytecode_compact_offset);
        fi.bytecode_compact_size = record.bytecode_compact_size;
        funcs.push_back(std::move(fi));
    }
    return funcs;
}

std::vector<std::string> parse_csb_string_table(const std::vector<std::uint8_t>& data) {
    std::vector<std::string> out;
    const CsbLayoutInfo layout = probe_csb_layout(data);
    if (!layout.ok || layout.section_blob_count == 0) {
        return out;
    }

    std::size_t blob_block_start = 0;
    bool found_blob_block = false;
    for (const auto& block : layout.blocks) {
        if (block.name == "blob_records") {
            blob_block_start = block.start;
            found_blob_block = true;
            break;
        }
    }
    if (!found_blob_block || blob_block_start + 4 > data.size()) {
        return out;
    }

    std::size_t off = blob_block_start + 4;  // skip section_blob_count
    out.reserve(layout.section_blob_count);
    for (std::uint32_t i = 0; i < layout.section_blob_count; ++i) {
        if (off + 4 > data.size()) break;
        const std::uint32_t len = read_u32(data, off);
        off += 4;
        if (off + static_cast<std::size_t>(len) > data.size()) break;
        std::vector<std::uint8_t> tmp(
            data.begin() + static_cast<std::ptrdiff_t>(off),
            data.begin() + static_cast<std::ptrdiff_t>(off + static_cast<std::size_t>(len)));
        out.push_back(decode_ansi_to_utf8(tmp));
        off += static_cast<std::size_t>(len);
    }
    return out;
}

}  // namespace pal4::csb
