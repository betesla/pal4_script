#include <algorithm>
#include <array>
#include <cctype>
#include <cmath>
#include <cstring>
#include <cstdint>
#include <filesystem>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <map>
#include <optional>
#include <set>
#include <sstream>
#include <string>
#include <unordered_map>
#include <vector>

#include "pal4/csb_format.h"

namespace fs = std::filesystem;

using pal4::csb::CsbLayoutInfo;
using pal4::csb::FunctionInfo;
using pal4::csb::InfoStringTable;
using pal4::csb::opcode_len;
using pal4::csb::parse_function_table;
using pal4::csb::parse_csb_string_table;
using pal4::csb::parse_info_string_table;
using pal4::csb::probe_csb_layout;
using pal4::csb::read_file_bytes;
using pal4::csb::read_i32;
using pal4::csb::read_u16;
using pal4::csb::read_u32;
using pal4::csb::vm_opcode_len;

struct Event {
    int step = 0;
    std::uint32_t offset = 0;
    std::uint8_t opcode = 0;
    std::int32_t api_id = 0;
    std::string api_name;
    std::vector<std::string> args;
    std::vector<std::string> inferred_strings;
    bool implemented = false;
};

static std::string json_escape(const std::string& s) {
    std::ostringstream out;
    for (unsigned char c : s) {
        switch (c) {
        case '\\': out << "\\\\"; break;
        case '"': out << "\\\""; break;
        case '\n': out << "\\n"; break;
        case '\r': out << "\\r"; break;
        case '\t': out << "\\t"; break;
        default:
            if (c < 0x20) {
                out << "\\u" << std::hex;
                out.width(4);
                out.fill('0');
                out << static_cast<int>(c);
                out << std::dec;
            } else {
                out << static_cast<char>(c);
            }
        }
    }
    return out.str();
}

static std::unordered_map<int, std::string> load_runtime_api_name_map() {
    std::unordered_map<int, std::string> out;
    fs::path p = fs::path("spec") / "native_api_map.runtime.json";
    if (!fs::exists(p)) {
        p = fs::path("spec") / "native_api_map.json";
    }
    std::ifstream f(p, std::ios::binary);
    if (!f) return out;
    std::string line;
    std::optional<int> current_id;
    while (std::getline(f, line)) {
        auto id_pos = line.find("\"script_func_id\"");
        if (id_pos != std::string::npos) {
            auto colon = line.find(':', id_pos);
            if (colon != std::string::npos) {
                std::string num = line.substr(colon + 1);
                try {
                    current_id = std::stoi(num);
                } catch (...) {
                    current_id.reset();
                }
            }
            continue;
        }
        auto name_pos = line.find("\"api_name\"");
        if (name_pos != std::string::npos && current_id.has_value()) {
            auto q1 = line.find('"', line.find(':', name_pos) + 1);
            if (q1 == std::string::npos) continue;
            auto q2 = line.find('"', q1 + 1);
            if (q2 == std::string::npos) continue;
            out[*current_id] = line.substr(q1 + 1, q2 - q1 - 1);
            current_id.reset();
        }
    }
    return out;
}

static const std::unordered_map<int, std::string>& api_name_map() {
    static const std::unordered_map<int, std::string> kMap = load_runtime_api_name_map();
    return kMap;
}

static int print_api_name(const std::string& id_text) {
    try {
        const int id = std::stoi(id_text);
        const auto& names = api_name_map();
        auto it = names.find(id);
        std::cout << "{\n";
        std::cout << "  \"id\": " << id << ",\n";
        std::cout << "  \"found\": " << (it != names.end() ? "true" : "false") << ",\n";
        std::cout << "  \"name\": \"" << json_escape(it != names.end() ? it->second : "") << "\",\n";
        std::cout << "  \"map_size\": " << names.size() << "\n";
        std::cout << "}\n";
        return 0;
    } catch (...) {
        std::cerr << "invalid api id: " << id_text << "\n";
        return 2;
    }
}

static bool api_implemented(int id) {
    return api_name_map().find(id) != api_name_map().end();
}

static std::string opcode_name(std::uint8_t op) {
    // Keep the canonical 0x00..0x7A labels aligned with docs/字节码表.md.
    // Higher opcodes still fall back to OP_0xXX until their semantics are recovered.
    static const auto kOpcodeNames = [] {
        std::array<const char*, 0x7B> names{};
        names.fill(nullptr);

        names[0x00] = "STACK_POPN";
        names[0x01] = "STACK_PUSH_ZERO_N";
        names[0x02] = "PUSH_U32";
        names[0x03] = "LOAD_INDIRECT";
        names[0x04] = "LOAD_LOCAL";
        names[0x05] = "STORE_REF";
        names[0x06] = "STORE_REF_POP";
        names[0x07] = "LOAD_LOCAL_ADDR";
        names[0x08] = "STORE_LOCAL";
        names[0x09] = "SWAP_TOP2";
        names[0x0A] = "SAVE_TEMP";
        names[0x0B] = "LOAD_TEMP";
        names[0x0C] = "CALL_SCRIPT";
        names[0x0D] = "INIT_SCRIPT";
        names[0x0E] = "SKIP_CODE";
        names[0x0F] = "JUMP_IF_FALSE";
        names[0x10] = "JUMP_IF_TRUE";
        names[0x11] = "LOGICAL_NOT";
        names[0x12] = "TO_BOOL";
        names[0x13] = "IS_NEGATIVE";
        names[0x14] = "IS_NONNEGATIVE";
        names[0x15] = "IS_POSITIVE";
        names[0x16] = "IS_NONPOSITIVE";
        names[0x17] = "INT_ADD";
        names[0x18] = "INT_SUB";
        names[0x19] = "INT_MUL";
        names[0x1A] = "INT_DIV";
        names[0x1B] = "INT_MOD";
        names[0x1C] = "INT_NEG";
        names[0x1D] = "INT_CMP";
        names[0x1E] = "INT_INC";
        names[0x1F] = "INT_DEC";
        names[0x20] = "INT_TO_FLOAT";
        names[0x21] = "FLOAT_ADD";
        names[0x22] = "FLOAT_SUB";
        names[0x23] = "FLOAT_MUL";
        names[0x24] = "FLOAT_DIV";
        names[0x25] = "FLOAT_MOD";
        names[0x26] = "FLOAT_NEG";
        names[0x27] = "FLOAT_CMP";
        names[0x28] = "FLOAT_INC";
        names[0x29] = "FLOAT_DEC";
        names[0x2A] = "FLOAT_TO_INT";
        names[0x2B] = "BIT_NOT";
        names[0x2C] = "BIT_AND";
        names[0x2D] = "BIT_OR";
        names[0x2E] = "BIT_XOR";
        names[0x2F] = "SHL";
        names[0x30] = "SHR";
        names[0x31] = "SAR";
        names[0x32] = "I64_TO_FLOAT";
        names[0x33] = "FLOAT_TO_INT_ALT";
        names[0x34] = "PTR_CMP";
        names[0x35] = "LOAD_I8";
        names[0x36] = "LOAD_I16";
        names[0x37] = "LOAD_U8";
        names[0x38] = "LOAD_U16";
        names[0x39] = "STORE_I8";
        names[0x3A] = "STORE_I16";
        names[0x3B] = "INC_I16";
        names[0x3C] = "INC_I8";
        names[0x3D] = "DEC_I16";
        names[0x3E] = "DEC_I8";
        names[0x3F] = "PUSH_ZERO";
        names[0x40] = "MEMCPY";
        names[0x41] = "LOAD_GLOBAL_IMM";
        names[0x42] = "PUSH_U32_PAIR";
        names[0x43] = "STORE_PAIR";
        names[0x44] = "LOAD_PAIR";
        names[0x45] = "DOUBLE_NEG";
        names[0x46] = "DOUBLE_INC";
        names[0x47] = "DOUBLE_DEC";
        names[0x48] = "DOUBLE_ADD";
        names[0x49] = "DOUBLE_SUB";
        names[0x4A] = "DOUBLE_MUL";
        names[0x4B] = "DOUBLE_DIV";
        names[0x4C] = "DOUBLE_MOD";
        names[0x4D] = "SWAP_PAIR";
        names[0x4E] = "DOUBLE_CMP";
        names[0x4F] = "DOUBLE_TO_INT";
        names[0x50] = "DOUBLE_TO_INT_ALT";
        names[0x51] = "INT_TO_DOUBLE";
        names[0x52] = "FLOAT_TO_DOUBLE";
        names[0x53] = "DOUBLE_TO_FLOAT";
        names[0x54] = "PUSH_DOUBLE_CONST";
        names[0x55] = "SKIP_INLINE_ARGS";
        names[0x56] = "SAVE_REG1";
        names[0x57] = "SAVE_REG2";
        names[0x58] = "RESTORE_REG1";
        names[0x59] = "RESTORE_REG2";
        names[0x5A] = "PUSH_STR_IDX16";
        names[0x5B] = "JMP_IF_NEG_SKIP";
        names[0x5C] = "JMP_IF_NONNEG_SKIP";
        names[0x5D] = "JMP_IF_POS_SKIP";
        names[0x5E] = "JMP_IF_NONPOS_SKIP";
        names[0x5F] = "CMP_IMM_U32";
        names[0x60] = "CMP_IMM_I32";
        names[0x61] = "CALL_NATIVE";
        names[0x62] = "CALL_DISPATCH";
        names[0x63] = "LOAD_GLOBAL";
        names[0x64] = "STORE_GLOBAL";
        names[0x65] = "ADD_IMM";
        names[0x66] = "SUB_IMM";
        names[0x67] = "FCMP_IMM";
        names[0x68] = "FADD_IMM";
        names[0x69] = "FSUB_IMM";
        names[0x6A] = "MUL_IMM";
        names[0x6B] = "FMUL_IMM";
        names[0x6C] = "DEBUG_BREAK";
        names[0x6D] = "LOAD_RESOURCE";
        names[0x6E] = "FREE_RESOURCE";
        names[0x6F] = "SAVE_LOCAL_ZERO";
        names[0x70] = "RESTORE_LOCAL";
        names[0x71] = "MOVE_LOCAL_TO_SLOT";
        names[0x72] = "RESOURCE_HANDLE_ASSIGN";
        names[0x73] = "NULL_CHECK";
        names[0x74] = "DEREF_BYTE_LOAD";
        names[0x75] = "DEREF_WORD_LOAD";
        names[0x76] = "LOAD_LOCAL_BY_INDEX";
        names[0x77] = "LOAD_LOCAL_ADDR_BY_INDEX";
        names[0x78] = "ROTATE3_LEFT";
        names[0x79] = "ROTATE3_RIGHT";
        names[0x7A] = "LOAD_RESOURCE_DESC";
        return names;
    }();

    if (op <= 0x7A && kOpcodeNames[op] != nullptr) {
        return kOpcodeNames[op];
    }

    std::ostringstream oss;
    oss << "OP_0x" << std::hex << std::uppercase << std::setw(2) << std::setfill('0')
        << static_cast<int>(op);
    return oss.str();
}

static std::string format_arg(std::uint32_t v, const std::vector<std::string>& strings) {
    if ((v & 0x80000000u) != 0u) {
        std::uint32_t idx = v & 0x7FFFFFFFu;
        if (idx < strings.size()) return "str_idx:" + std::to_string(idx) + ":" + strings[idx];
        return "str_idx:" + std::to_string(idx);
    }
    std::ostringstream oss;
    oss << "0x" << std::hex << std::uppercase << v;
    return oss.str();
}

static std::string format_api_arg(
    std::int32_t api_id,
    std::uint32_t v,
    const std::vector<std::string>& strings,
    const std::unordered_map<std::uint32_t, std::string>& string_heap) {
    // Prefer interned dynamic strings first.
    auto it = string_heap.find(v);
    if (it != string_heap.end()) return "str:" + it->second;
    // String-table index arguments are only mapped for known string-consuming APIs.
    if ((api_id == -19 || api_id == -65 || api_id == -297) && v < strings.size()) {
        return "str_idx:" + std::to_string(v) + ":" + strings[v];
    }
    return format_arg(v, strings);
}

static std::string format_target(std::uint32_t t) {
    std::ostringstream oss;
    oss << "L_" << std::setfill('0') << std::setw(6) << t;
    return oss.str();
}

enum ScriptState {
    SCRIPT_INITIALIZED = 1,
    SCRIPT_READY = 2,
    SCRIPT_EXECUTING = 3,
    SCRIPT_COMPLETED = 4,
    SCRIPT_EXCEPTION = 5,
    SCRIPT_PAUSED = 6,
};

struct RuntimeResult {
    int result_code = -1;
    int final_state = SCRIPT_INITIALIZED;
    std::string exception;
    int instruction_count = 0;
    std::uint32_t final_pc = 0;
    std::uint32_t last_opcode_offset = 0;
    std::uint8_t last_opcode = 0;
};

struct DispatchEntry {
    std::uint16_t dispatch_idx = 0;
    std::int32_t encoded_id = -1;
};

struct BytecodeOffsetMap {
    std::unordered_map<std::uint32_t, std::uint32_t> compact_to_vm;
    std::unordered_map<std::uint32_t, std::uint32_t> vm_to_compact;
};

struct ResourceDescriptor {
    std::uint32_t resource_id = 0;
    std::uint32_t load_ptr = 0;
    std::uint32_t release_kind_assign_old = 0;
    std::uint32_t release_kind_assign_new = 0;
    std::uint32_t release_kind_free = 0;
};

struct HostCallResult {
    bool implemented = false;
    bool error = false;
    std::string error_message;
    bool has_return = false;
    std::uint32_t return_lo = 0;
    std::uint32_t return_hi = 0;
    int state_after_call = -1;
};

struct IHostApiAdapter {
    virtual ~IHostApiAdapter() = default;
    virtual HostCallResult invoke(
        std::int32_t api_id,
        const std::vector<std::uint32_t>& args,
        std::uint32_t resource_handle,
        std::uint32_t call_index) = 0;
};

struct DefaultHostApiAdapter final : IHostApiAdapter {
    HostCallResult invoke(
        std::int32_t api_id,
        const std::vector<std::uint32_t>& args,
        std::uint32_t resource_handle,
        std::uint32_t call_index) override {
        (void)args;
        (void)resource_handle;
        HostCallResult r;
        r.implemented = api_implemented(api_id);
        if (api_id == -19) {
            // Keep deterministic return handle for StringBuffer_CreateWithCString.
            r.has_return = true;
            r.return_lo = 0x50000000u + call_index;
            return r;
        }
        if (api_id == -240) {
            // giTalk is frequently followed by RESTORE_LOCAL + NULL_CHECK in script flows,
            // so keep a stable non-null opaque handle to let the dialogue path progress.
            r.has_return = true;
            r.return_lo = 0x52000000u + call_index;
            return r;
        }
        r.has_return = false;
        return r;
    }
};

struct ExecutionContext {
    const std::vector<std::uint8_t>* data = nullptr;
    const std::vector<std::string>* strings = nullptr;
    const std::unordered_map<int, std::string>* api_names = nullptr;
    const std::vector<FunctionInfo>* funcs = nullptr;
    std::vector<Event>* events = nullptr;
    IHostApiAdapter* host_api = nullptr;
    std::vector<std::uint32_t> stack;
    std::vector<std::uint32_t> call_return_pc;
    std::vector<std::uint32_t> call_function_entry;
    std::vector<std::size_t> frame_stack_size;
    std::size_t pc = 0;
    std::size_t entry = 0;
    std::uint32_t current_function_entry = 0;
    std::uint32_t max_steps = 0;
    std::uint32_t pending_argc = 0;
    int state = SCRIPT_INITIALIZED;
    int execution_level = 0;
    int steps = 0;
    std::uint32_t last_opcode_offset = 0;
    std::uint8_t last_opcode = 0;
    std::uint32_t reg_0ab = 0;
    std::uint32_t reg_56_1 = 0;
    std::uint32_t reg_56_2 = 0;
    std::uint32_t reg_6f = 0;
    std::uint32_t last_5a_content_ptr = 0;
    std::uint32_t heap_next = 0x01000000u;
    std::uint32_t string_next = 0x51000000u;
    std::unordered_map<std::uint32_t, std::uint32_t> memory;
    std::unordered_map<std::uint32_t, std::uint32_t> globals;
    std::unordered_map<std::uint16_t, std::uint32_t> locals;
    std::unordered_map<std::uint32_t, std::uint32_t> heap_allocations;
    std::unordered_map<std::uint32_t, std::string> string_heap;
    std::unordered_map<std::uint16_t, std::int32_t> dispatch_table;
    std::unordered_map<std::uint32_t, BytecodeOffsetMap> bytecode_offset_maps;
    std::uint32_t dispatch_table_base = 0;
    bool dispatch_table_from_binary = false;
    std::uint32_t script_slot_id = 0xFFFFFFFFu;
    std::unordered_map<std::uint32_t, ResourceDescriptor> resource_descriptors;
    std::unordered_map<std::uint32_t, std::uint32_t> resource_handle_type;
    std::unordered_map<std::uint32_t, std::uint32_t> resource_refcount;
    std::uint32_t dispatch_resolve_count = 0;
    std::uint32_t resource_alloc_count = 0;
    std::uint32_t resource_release_count = 0;
    std::uint32_t host_api_call_count = 0;
    std::uint32_t host_api_error_count = 0;
    bool executing_flag = false;
    bool interrupt_flag = false;
    bool exception_flag = false;
    std::string exception_message;
};

static void runtime_error(ExecutionContext& ctx, const std::string& msg) {
    ctx.exception_flag = true;
    ctx.exception_message = msg;
    ctx.state = SCRIPT_PAUSED;
}

static std::uint32_t make_resource_handle(std::uint32_t resource_id, std::uint32_t seq) {
    return 0x60000000u | ((resource_id & 0xFFFu) << 12) | (seq & 0xFFFu);
}

static std::uint32_t script_load_resource_by_id(ExecutionContext& ctx, std::uint32_t resource_id) {
    const std::uint32_t seq = ++ctx.resource_alloc_count;
    const std::uint32_t handle = make_resource_handle(resource_id, seq);
    ctx.resource_handle_type[handle] = resource_id;
    ctx.resource_refcount[handle] = 1;
    return handle;
}

static void release_resource_handle(ExecutionContext& ctx, std::uint32_t handle, std::uint32_t /*kind*/) {
    if (handle == 0) return;
    auto it = ctx.resource_refcount.find(handle);
    if (it == ctx.resource_refcount.end()) return;
    ++ctx.resource_release_count;
    if (it->second > 1) {
        --it->second;
        return;
    }
    ctx.resource_refcount.erase(it);
    ctx.resource_handle_type.erase(handle);
}

static const ResourceDescriptor* get_resource_descriptor(const ExecutionContext& ctx, std::uint32_t resource_id) {
    auto it = ctx.resource_descriptors.find(resource_id);
    if (it == ctx.resource_descriptors.end()) return nullptr;
    return &it->second;
}

static void build_resource_descriptors(ExecutionContext& ctx) {
    ctx.resource_descriptors.clear();
    if (!ctx.data) return;
    std::set<std::uint32_t> ids;
    for (std::size_t pc = 0; pc < ctx.data->size();) {
        const std::uint8_t op = (*ctx.data)[pc];
        const int len = opcode_len(op, *ctx.data, pc);
        if (len <= 0 || pc + static_cast<std::size_t>(len) > ctx.data->size()) break;
        if ((op == 0x6D || op == 0x6E || op == 0x72 || op == 0x7A) && len >= 8) {
            ids.insert(read_u32(*ctx.data, pc + 1));
        }
        pc += static_cast<std::size_t>(len);
    }
    for (std::uint32_t id : ids) {
        if (id == 0xFFFFFFFFu) continue;
        ResourceDescriptor d;
        d.resource_id = id;
        d.load_ptr = 0x70000000u | (id & 0xFFFFu);
        d.release_kind_assign_old = 0x10000000u | (id & 0xFFFFu);
        d.release_kind_assign_new = 0x20000000u | (id & 0xFFFFu);
        d.release_kind_free = 0x30000000u | (id & 0xFFFFu);
        ctx.resource_descriptors[id] = d;
    }
}

static std::size_t script_prepare_stack_frame(ExecutionContext& ctx) {
    const std::size_t base = ctx.stack.size();
    ctx.frame_stack_size.push_back(base);
    return base;
}

static const FunctionInfo* find_function_by_entry(const ExecutionContext& ctx, std::uint32_t entry) {
    if (!ctx.funcs) return nullptr;
    for (const auto& fn : *ctx.funcs) {
        if (fn.entry_offset == entry) return &fn;
    }
    return nullptr;
}

static const BytecodeOffsetMap* get_bytecode_offset_map(ExecutionContext& ctx, std::uint32_t function_entry) {
    auto existing = ctx.bytecode_offset_maps.find(function_entry);
    if (existing != ctx.bytecode_offset_maps.end()) return &existing->second;

    const FunctionInfo* fn = find_function_by_entry(ctx, function_entry);
    if (!fn || !ctx.data) return nullptr;

    BytecodeOffsetMap built;
    std::uint32_t compact_rel = 0;
    std::uint32_t vm_rel = 0;
    while (compact_rel < fn->bytecode_compact_size) {
        const std::size_t pc = static_cast<std::size_t>(fn->entry_offset + compact_rel);
        if (pc >= ctx.data->size()) break;
        const std::uint8_t op = (*ctx.data)[pc];
        const int compact_len = opcode_len(op, *ctx.data, pc);
        const int vm_len = vm_opcode_len(op);
        if (compact_len <= 0 || vm_len <= 0) break;
        built.compact_to_vm.emplace(compact_rel, vm_rel);
        built.vm_to_compact.emplace(vm_rel, compact_rel);
        compact_rel += static_cast<std::uint32_t>(compact_len);
        vm_rel += static_cast<std::uint32_t>(vm_len);
    }
    built.compact_to_vm.emplace(compact_rel, vm_rel);
    built.vm_to_compact.emplace(vm_rel, compact_rel);

    auto inserted = ctx.bytecode_offset_maps.emplace(function_entry, std::move(built));
    return &inserted.first->second;
}

static std::size_t translate_vm_relative_target(
    ExecutionContext& ctx,
    std::int32_t vm_relative_delta,
    std::uint32_t vm_instruction_len) {
    const std::uint32_t function_entry = ctx.current_function_entry;
    const BytecodeOffsetMap* map = get_bytecode_offset_map(ctx, function_entry);
    if (!map) {
        return ctx.pc + static_cast<std::size_t>(vm_relative_delta + static_cast<std::int32_t>(vm_instruction_len));
    }

    const std::uint32_t compact_rel = static_cast<std::uint32_t>(ctx.pc - function_entry);
    auto current = map->compact_to_vm.find(compact_rel);
    if (current == map->compact_to_vm.end()) {
        return ctx.pc + static_cast<std::size_t>(vm_relative_delta + static_cast<std::int32_t>(vm_instruction_len));
    }

    const std::int64_t target_vm_rel =
        static_cast<std::int64_t>(current->second) +
        static_cast<std::int64_t>(vm_relative_delta) +
        static_cast<std::int64_t>(vm_instruction_len);
    if (target_vm_rel < 0) {
        return ctx.pc;
    }

    auto target = map->vm_to_compact.find(static_cast<std::uint32_t>(target_vm_rel));
    if (target == map->vm_to_compact.end()) {
        return ctx.pc;
    }
    return static_cast<std::size_t>(function_entry + target->second);
}

static std::uint32_t script_get_bytecode(const ExecutionContext& ctx, std::uint16_t idx) {
    if (!ctx.funcs || ctx.funcs->empty()) return 0;
    if (idx < ctx.funcs->size()) return (*ctx.funcs)[idx].entry_offset;
    return 0;
}

static std::uint32_t script_get_data_by_encoded_id(const ExecutionContext& ctx, std::uint32_t encoded_id) {
    // csb.cpp::scriptGetDataByEncodedId:
    //   idx = (encoded_id >> 16) & 0x3FF;
    //   if idx in range(scriptDataArrayCount) -> return scriptDataArray[idx]
    const std::uint32_t script_slot = (encoded_id >> 16) & 0x3FFu;
    if (ctx.script_slot_id != 0xFFFFFFFFu && script_slot != ctx.script_slot_id) return 0;
    return script_get_bytecode(ctx, static_cast<std::uint16_t>(encoded_id & 0xFFFFu));
}

static void build_dispatch_table(ExecutionContext& ctx) {
    ctx.dispatch_table.clear();
    ctx.script_slot_id = 0xFFFFFFFFu;
    ctx.dispatch_table_base = 0;
    ctx.dispatch_table_from_binary = false;
    ctx.script_slot_id = 0xFFFFFFFFu;
    if (!ctx.data || ctx.data->empty()) return;

    std::set<std::uint16_t> observed_indices;
    for (std::size_t pc = 0; pc + 5 <= ctx.data->size();) {
        const std::uint8_t op = (*ctx.data)[pc];
        const int len = opcode_len(op, *ctx.data, pc);
        if (len <= 0 || pc + static_cast<std::size_t>(len) > ctx.data->size()) {
            ++pc;
            continue;
        }
        if (op == 0x62 && len == 5) {
            observed_indices.insert(static_cast<std::uint16_t>(read_u32(*ctx.data, pc + 1) & 0xFFFFu));
        }
        pc += static_cast<std::size_t>(len);
    }
    if (observed_indices.empty()) return;

    struct Block {
        std::size_t off = 0;
        std::unordered_map<std::uint16_t, std::int32_t> table;
        std::set<std::uint32_t> slots;
    };
    std::vector<Block> candidates;
    for (std::size_t off = 0; off + 16 <= ctx.data->size(); ++off) {
        const std::uint32_t first_idx32 = read_u32(*ctx.data, off);
        if (first_idx32 > 0xFFFFu) continue;
        std::size_t cur = off;
        std::uint32_t expect_idx = first_idx32;
        Block b;
        b.off = off;
        while (cur + 8 <= ctx.data->size()) {
            const std::uint32_t idx32 = read_u32(*ctx.data, cur);
            if (idx32 != expect_idx || idx32 > 0xFFFFu) break;
            const std::uint32_t encoded = read_u32(*ctx.data, cur + 4);
            if (encoded != 0xFFFFFFFFu) b.slots.insert((encoded >> 16) & 0x3FFu);
            b.table[static_cast<std::uint16_t>(idx32)] = (encoded == 0xFFFFFFFFu) ? -1 : static_cast<std::int32_t>(encoded);
            cur += 8;
            ++expect_idx;
        }
        if (b.table.size() < 2) continue;
        bool covers_all = true;
        for (const std::uint16_t idx : observed_indices) {
            if (b.table.find(idx) == b.table.end()) {
                covers_all = false;
                break;
            }
        }
        if (covers_all) candidates.push_back(std::move(b));
    }
    if (candidates.size() != 1) return;
    ctx.dispatch_table = std::move(candidates.front().table);
    ctx.dispatch_table_base = static_cast<std::uint32_t>(candidates.front().off);
    ctx.dispatch_table_from_binary = true;
    if (candidates.front().slots.size() == 1) {
        ctx.script_slot_id = *candidates.front().slots.begin();
    }
}

static int script_execute_function(
    ExecutionContext& ctx,
    std::int32_t id,
    std::uint32_t resource_handle,
    std::uint32_t* return_value_out = nullptr) {
    Event ev;
    ev.step = static_cast<int>(ctx.events->size() + 1);
    ev.offset = static_cast<std::uint32_t>(ctx.pc);
    ev.opcode = 0x61;
    ev.api_id = id;
    auto it = ctx.api_names->find(id);
    ev.api_name = it == ctx.api_names->end() ? ("api_" + std::to_string(id)) : it->second;
    ev.implemented = false;

    const std::size_t argc = 0;
    const std::size_t begin = ctx.stack.size();
    const std::size_t snapshot_count = std::min<std::size_t>(4, ctx.stack.size());
    const std::size_t snapshot_begin = ctx.stack.size() - snapshot_count;
    for (std::size_t i = snapshot_begin; i < ctx.stack.size(); ++i) {
        const std::uint32_t v = ctx.stack[i];
        ev.args.push_back(format_api_arg(id, v, *ctx.strings, ctx.string_heap));
    }

    if (resource_handle != 0) {
        std::ostringstream oss;
        oss << "resource:0x" << std::hex << std::uppercase << resource_handle;
        ev.args.push_back(oss.str());
    }

    if (id == -19) {
        for (const auto& a : ev.args) {
            std::size_t p = a.find("str_idx:");
            if (p == std::string::npos) continue;
            p = a.find(':', p + 8);
            if (p != std::string::npos && p + 1 < a.size()) ev.inferred_strings.push_back(a.substr(p + 1));
            continue;
        }
        for (const auto& a : ev.args) {
            std::size_t p = a.find("csb_str_id:");
            if (p == std::string::npos) continue;
            p = a.find(':', p + 11);
            if (p != std::string::npos && p + 1 < a.size()) ev.inferred_strings.push_back(a.substr(p + 1));
        }
    }

    std::vector<std::uint32_t> args_raw;
    args_raw.reserve(argc + (resource_handle != 0 ? 1 : 0));
    for (std::size_t i = begin; i < ctx.stack.size(); ++i) args_raw.push_back(ctx.stack[i]);
    if (resource_handle != 0) args_raw.push_back(resource_handle);

    ++ctx.host_api_call_count;
    HostCallResult call_result;
    if (ctx.host_api) {
        call_result = ctx.host_api->invoke(
            id,
            args_raw,
            resource_handle,
            static_cast<std::uint32_t>(ctx.events->size() + 1));
    } else {
        call_result.implemented = api_implemented(id);
    }
    ev.implemented = call_result.implemented;
    if (call_result.error) {
        ++ctx.host_api_error_count;
        runtime_error(ctx, call_result.error_message.empty() ? "host api error" : call_result.error_message);
    }
    if (call_result.state_after_call >= SCRIPT_INITIALIZED && call_result.state_after_call <= SCRIPT_PAUSED) {
        ctx.state = call_result.state_after_call;
    }
    const std::uint32_t retv = call_result.has_return ? call_result.return_lo : 0;
    if (return_value_out) *return_value_out = retv;
    // csb.cpp writes Script_ExecuteFunction return slot to execution-context +128.
    // In this runtime, that slot is modeled by reg_6f and consumed by opcode 0x70.
    ctx.reg_6f = retv;
    ctx.pending_argc = 0;
    ctx.events->push_back(std::move(ev));
    return 0;
}

static bool enter_script_call(ExecutionContext& ctx, std::uint32_t target, int len) {
    if (!ctx.data || target == 0 || target >= ctx.data->size()) return false;
    script_prepare_stack_frame(ctx);
    ctx.call_return_pc.push_back(static_cast<std::uint32_t>(ctx.pc + static_cast<std::size_t>(len)));
    ctx.call_function_entry.push_back(ctx.current_function_entry);
    ++ctx.execution_level;
    ctx.current_function_entry = target;
    ctx.pc = target;
    return true;
}

static bool return_from_script_call(ExecutionContext& ctx) {
    if (ctx.execution_level <= 0 || ctx.call_return_pc.empty()) return false;
    ctx.pc = ctx.call_return_pc.back();
    ctx.call_return_pc.pop_back();
    if (!ctx.call_function_entry.empty()) {
        ctx.current_function_entry = ctx.call_function_entry.back();
        ctx.call_function_entry.pop_back();
    }
    if (ctx.frame_stack_size.size() > 1) {
        const std::size_t frame_base = ctx.frame_stack_size.back();
        ctx.frame_stack_size.pop_back();
        if (ctx.stack.size() > frame_base) {
            ctx.stack.resize(frame_base);
        }
    }
    --ctx.execution_level;
    ctx.state = SCRIPT_EXECUTING;
    return true;
}

static std::int32_t to_i32(std::uint32_t v) {
    return static_cast<std::int32_t>(v);
}

static std::uint32_t to_u32(std::int64_t v) {
    return static_cast<std::uint32_t>(v & 0xFFFFFFFFLL);
}

static std::uint32_t pop_u32(ExecutionContext& ctx, std::uint32_t def = 0) {
    if (ctx.stack.empty()) return def;
    std::uint32_t v = ctx.stack.back();
    ctx.stack.pop_back();
    return v;
}

static std::uint32_t peek_u32(const ExecutionContext& ctx, std::size_t depth = 0, std::uint32_t def = 0) {
    if (ctx.stack.size() <= depth) return def;
    return ctx.stack[ctx.stack.size() - 1 - depth];
}

static float bits_to_float(std::uint32_t bits) {
    float out = 0.0f;
    std::memcpy(&out, &bits, sizeof(float));
    return out;
}

static std::uint32_t float_to_bits(float v) {
    std::uint32_t out = 0;
    std::memcpy(&out, &v, sizeof(float));
    return out;
}

static constexpr std::uint32_t kLocalAddrTag = 0xE0000000u;

static bool is_local_addr(std::uint32_t addr) {
    return (addr & 0xFFFF0000u) == kLocalAddrTag;
}

static std::uint32_t make_local_addr(std::uint16_t off) {
    return kLocalAddrTag | static_cast<std::uint32_t>(off);
}

static std::uint32_t read_mem32(ExecutionContext& ctx, std::uint32_t addr) {
    if (is_local_addr(addr)) {
        const std::uint16_t off = static_cast<std::uint16_t>(addr & 0xFFFFu);
        auto it_local = ctx.locals.find(off);
        return (it_local == ctx.locals.end()) ? 0u : it_local->second;
    }
    if (addr < ctx.stack.size()) return ctx.stack[addr];
    auto it = ctx.memory.find(addr);
    if (it != ctx.memory.end()) return it->second;
    return 0;
}

static void write_mem32(ExecutionContext& ctx, std::uint32_t addr, std::uint32_t v) {
    if (is_local_addr(addr)) {
        const std::uint16_t off = static_cast<std::uint16_t>(addr & 0xFFFFu);
        ctx.locals[off] = v;
        return;
    }
    if (addr < ctx.stack.size()) {
        ctx.stack[addr] = v;
        return;
    }
    ctx.memory[addr] = v;
}

static std::uint32_t intern_string(ExecutionContext& ctx, const std::string& s) {
    std::uint32_t h = ctx.string_next++;
    ctx.string_heap[h] = s;
    return h;
}

static bool vm_execute_step(ExecutionContext& ctx) {
    if (ctx.steps >= static_cast<int>(ctx.max_steps)) {
        ctx.state = SCRIPT_PAUSED;
        return false;
    }
    if (!ctx.data || ctx.pc >= ctx.data->size()) {
        ctx.state = SCRIPT_COMPLETED;
        return false;
    }

    const std::uint8_t op = (*ctx.data)[ctx.pc];
    ctx.last_opcode_offset = static_cast<std::uint32_t>(ctx.pc);
    ctx.last_opcode = op;
    const int len = opcode_len(op, *ctx.data, ctx.pc);
    if (len <= 0 || ctx.pc + static_cast<std::size_t>(len) > ctx.data->size()) {
        ctx.state = SCRIPT_COMPLETED;
        return false;
    }

    ++ctx.steps;
    const std::uint32_t imm16 = read_u16(*ctx.data, ctx.pc + 1);
    const std::uint32_t imm32 = read_u32(*ctx.data, ctx.pc + 1);

    switch (op) {
    case 0x00:
        for (std::uint16_t i = 0; i < imm16 && !ctx.stack.empty(); ++i) ctx.stack.pop_back();
        break;
    case 0x01:
        for (std::uint16_t i = 0; i < imm16; ++i) ctx.stack.push_back(0);
        break;
    case 0x02:
        ctx.stack.push_back(imm32);
        break;
    case 0x03: {
        const std::uint32_t addr = peek_u32(ctx);
        if (!ctx.stack.empty()) ctx.stack.back() = read_mem32(ctx, addr);
        break;
    }
    case 0x04: {
        auto it_local = ctx.locals.find(imm16);
        ctx.stack.push_back(it_local == ctx.locals.end() ? 0u : it_local->second);
        break;
    }
    case 0x05: {
        const std::uint32_t addr = peek_u32(ctx, 0);
        const std::uint32_t value = peek_u32(ctx, 1);
        write_mem32(ctx, addr, value);
        (void)pop_u32(ctx);
        break;
    }
    case 0x06: {
        const std::uint32_t addr = peek_u32(ctx, 0);
        const std::uint32_t value = peek_u32(ctx, 1);
        write_mem32(ctx, addr, value);
        (void)pop_u32(ctx);
        (void)pop_u32(ctx);
        break;
    }
    case 0x07:
        ctx.stack.push_back(make_local_addr(imm16));
        break;
    case 0x08: {
        const std::uint32_t v = pop_u32(ctx);
        ctx.locals[imm16] = v;
        break;
    }
    case 0x09: {
        if (ctx.stack.size() >= 2) std::swap(ctx.stack[ctx.stack.size() - 1], ctx.stack[ctx.stack.size() - 2]);
        break;
    }
    case 0x0A:
        // csb.cpp: v108 = *stackPointer; (save top, no pop)
        ctx.reg_0ab = peek_u32(ctx);
        break;
    case 0x0B:
        // csb.cpp: push saved temp register
        ctx.stack.push_back(ctx.reg_0ab);
        break;
    case 0x0C: {
        const std::uint32_t target = script_get_bytecode(ctx, static_cast<std::uint16_t>(imm32));
        if (target == 0 || target >= ctx.data->size()) break;
        script_prepare_stack_frame(ctx);
        ctx.call_return_pc.push_back(static_cast<std::uint32_t>(ctx.pc + static_cast<std::size_t>(len)));
        ++ctx.execution_level;
        ctx.pc = target;
        return true;
    }
    case 0x0D:
        if (return_from_script_call(ctx)) {
            return true;
        }
        // Standalone runtime currently hosts a single script context only.
        ctx.state = SCRIPT_COMPLETED;
        ctx.pc += static_cast<std::size_t>(len);
        return false;
    case 0x0E:
        ctx.pc = translate_vm_relative_target(ctx, to_i32(imm32), 8);
        return true;
    case 0x0F: {
        const std::uint32_t cond = pop_u32(ctx);
        if (cond == 0) {
            ctx.pc = translate_vm_relative_target(ctx, to_i32(imm32), 8);
            return true;
        }
        break;
    }
    case 0x10: {
        const std::uint32_t cond = pop_u32(ctx);
        if (cond != 0) {
            ctx.pc = translate_vm_relative_target(ctx, to_i32(imm32), 8);
            return true;
        }
        break;
    }
    case 0x11:
        if (!ctx.stack.empty()) ctx.stack.back() = (ctx.stack.back() == 0) ? 1u : 0u;
        break;
    case 0x12:
        if (!ctx.stack.empty()) ctx.stack.back() = (ctx.stack.back() != 0) ? 1u : 0u;
        break;
    case 0x13:
        if (!ctx.stack.empty()) ctx.stack.back() = ((ctx.stack.back() & 0x80000000u) != 0) ? 1u : 0u;
        break;
    case 0x14:
        if (!ctx.stack.empty()) ctx.stack.back() = ((ctx.stack.back() & 0x80000000u) == 0) ? 1u : 0u;
        break;
    case 0x15:
        if (!ctx.stack.empty()) ctx.stack.back() = (to_i32(ctx.stack.back()) > 0) ? 1u : 0u;
        break;
    case 0x16:
        if (!ctx.stack.empty()) ctx.stack.back() = (to_i32(ctx.stack.back()) <= 0) ? 1u : 0u;
        break;
    case 0x17: {
        const std::uint32_t b = pop_u32(ctx);
        const std::uint32_t a = pop_u32(ctx);
        ctx.stack.push_back(to_u32(static_cast<std::int64_t>(a) + b));
        break;
    }
    case 0x18: {
        const std::uint32_t b = pop_u32(ctx);
        const std::uint32_t a = pop_u32(ctx);
        ctx.stack.push_back(to_u32(static_cast<std::int64_t>(a) - b));
        break;
    }
    case 0x19: {
        const std::uint32_t b = pop_u32(ctx);
        const std::uint32_t a = pop_u32(ctx);
        ctx.stack.push_back(to_u32(static_cast<std::uint64_t>(a) * b));
        break;
    }
    case 0x1A: {
        const std::int32_t b = to_i32(pop_u32(ctx));
        const std::int32_t a = to_i32(pop_u32(ctx));
        ctx.stack.push_back(b == 0 ? 0u : to_u32(static_cast<std::int64_t>(a / b)));
        break;
    }
    case 0x1B: {
        const std::int32_t b = to_i32(pop_u32(ctx));
        const std::int32_t a = to_i32(pop_u32(ctx));
        ctx.stack.push_back(b == 0 ? 0u : to_u32(static_cast<std::int64_t>(a % b)));
        break;
    }
    case 0x1C:
        if (!ctx.stack.empty()) ctx.stack.back() = to_u32(-static_cast<std::int64_t>(to_i32(ctx.stack.back())));
        break;
    case 0x1D: {
        const std::int32_t b = to_i32(pop_u32(ctx));
        const std::int32_t a = to_i32(pop_u32(ctx));
        ctx.stack.push_back((a < b) ? 0xFFFFFFFFu : ((a > b) ? 1u : 0u));
        break;
    }
    case 0x1E: {
        const std::uint32_t addr = peek_u32(ctx);
        write_mem32(ctx, addr, read_mem32(ctx, addr) + 1);
        break;
    }
    case 0x1F: {
        const std::uint32_t addr = peek_u32(ctx);
        write_mem32(ctx, addr, read_mem32(ctx, addr) - 1);
        break;
    }
    case 0x20:
        if (!ctx.stack.empty()) ctx.stack.back() = float_to_bits(static_cast<float>(to_i32(ctx.stack.back())));
        break;
    case 0x21: case 0x22: case 0x23: case 0x24: case 0x25: {
        const float b = bits_to_float(pop_u32(ctx));
        const float a = bits_to_float(pop_u32(ctx));
        float r = 0.0f;
        if (op == 0x21) r = a + b;
        else if (op == 0x22) r = a - b;
        else if (op == 0x23) r = a * b;
        else if (op == 0x24) r = (b == 0.0f) ? 0.0f : (a / b);
        else r = (b == 0.0f) ? 0.0f : std::fmod(a, b);
        ctx.stack.push_back(float_to_bits(r));
        break;
    }
    case 0x26:
        if (!ctx.stack.empty()) ctx.stack.back() = float_to_bits(-bits_to_float(ctx.stack.back()));
        break;
    case 0x27: {
        const float b = bits_to_float(pop_u32(ctx));
        const float a = bits_to_float(pop_u32(ctx));
        ctx.stack.push_back((a < b) ? 0xFFFFFFFFu : ((a > b) ? 1u : 0u));
        break;
    }
    case 0x28: case 0x29: {
        const std::uint32_t addr = peek_u32(ctx);
        float cur = bits_to_float(read_mem32(ctx, addr));
        cur += (op == 0x28) ? 1.0f : -1.0f;
        write_mem32(ctx, addr, float_to_bits(cur));
        break;
    }
    case 0x2A: case 0x33: case 0x4F: case 0x50:
        if (!ctx.stack.empty()) ctx.stack.back() = to_u32(static_cast<std::int64_t>(bits_to_float(ctx.stack.back())));
        break;
    case 0x2B:
        if (!ctx.stack.empty()) ctx.stack.back() = ~ctx.stack.back();
        break;
    case 0x2C: case 0x2D: case 0x2E: case 0x2F: case 0x30: case 0x31: {
        const std::uint32_t b = pop_u32(ctx);
        const std::uint32_t a = pop_u32(ctx);
        std::uint32_t r = 0;
        if (op == 0x2C) r = a & b;
        else if (op == 0x2D) r = a | b;
        else if (op == 0x2E) r = a ^ b;
        else if (op == 0x2F) r = a << (b & 0x1F);
        else if (op == 0x30) r = a >> (b & 0x1F);
        else r = to_u32(static_cast<std::int64_t>(to_i32(a) >> (b & 0x1F)));
        ctx.stack.push_back(r);
        break;
    }
    case 0x32:
        if (!ctx.stack.empty()) ctx.stack.back() = float_to_bits(static_cast<float>(to_i32(ctx.stack.back())));
        break;
    case 0x34: {
        const std::uint32_t b = pop_u32(ctx);
        const std::uint32_t a = pop_u32(ctx);
        ctx.stack.push_back((a < b) ? 0xFFFFFFFFu : ((a > b) ? 1u : 0u));
        break;
    }
    case 0x35: case 0x36: case 0x37: case 0x38: {
        const std::uint32_t addr = peek_u32(ctx);
        std::uint32_t v = read_mem32(ctx, addr);
        if (op == 0x35) v = to_u32(static_cast<std::int64_t>(static_cast<std::int8_t>(v & 0xFF)));
        else if (op == 0x36) v = to_u32(static_cast<std::int64_t>(static_cast<std::int16_t>(v & 0xFFFF)));
        else if (op == 0x37) v &= 0xFFu;
        else v &= 0xFFFFu;
        if (!ctx.stack.empty()) ctx.stack.back() = v;
        break;
    }
    case 0x39: case 0x3A: {
        const std::uint32_t addr = pop_u32(ctx);
        std::uint32_t v = pop_u32(ctx);
        if (op == 0x39) v &= 0xFFu; else v &= 0xFFFFu;
        write_mem32(ctx, addr, v);
        break;
    }
    case 0x3B: case 0x3C: case 0x3D: case 0x3E: {
        const std::uint32_t addr = peek_u32(ctx);
        std::uint32_t v = read_mem32(ctx, addr);
        if (op == 0x3B) v = (v & 0xFFFF0000u) | ((v + 1) & 0xFFFFu);
        else if (op == 0x3C) v = (v & 0xFFFFFF00u) | ((v + 1) & 0xFFu);
        else if (op == 0x3D) v = (v & 0xFFFF0000u) | ((v - 1) & 0xFFFFu);
        else v = (v & 0xFFFFFF00u) | ((v - 1) & 0xFFu);
        write_mem32(ctx, addr, v);
        break;
    }
    case 0x3F:
        ctx.stack.push_back(0);
        break;
    case 0x40:
        break;
    case 0x41:
        ctx.stack.push_back(ctx.globals[imm32]);
        break;
    case 0x42:
        ctx.stack.push_back(read_u32(*ctx.data, ctx.pc + 5));
        ctx.stack.push_back(read_u32(*ctx.data, ctx.pc + 1));
        break;
    case 0x43:
        (void)pop_u32(ctx); (void)pop_u32(ctx);
        break;
    case 0x44: {
        const std::uint32_t v = peek_u32(ctx);
        ctx.stack.push_back(v);
        break;
    }
    case 0x45: case 0x46: case 0x47: case 0x48: case 0x49: case 0x4A: case 0x4B: case 0x4C: case 0x4D: case 0x4E:
    case 0x51: case 0x52: case 0x53: case 0x54:
        // Double-related ops use float approximation in this runtime.
        if (op == 0x45) {
            if (!ctx.stack.empty()) {
                ctx.stack.back() = float_to_bits(-bits_to_float(ctx.stack.back()));
            }
        } else if (op == 0x46 || op == 0x47) {
            const std::uint32_t addr = peek_u32(ctx);
            float cur = bits_to_float(read_mem32(ctx, addr));
            cur += (op == 0x46) ? 1.0f : -1.0f;
            write_mem32(ctx, addr, float_to_bits(cur));
        } else if (op >= 0x48 && op <= 0x4C) {
            const float b = bits_to_float(pop_u32(ctx));
            const float a = bits_to_float(pop_u32(ctx));
            float r = 0.0f;
            if (op == 0x48) r = a + b;
            else if (op == 0x49) r = a - b;
            else if (op == 0x4A) r = a * b;
            else if (op == 0x4B) r = (b == 0.0f) ? 0.0f : (a / b);
            else r = (b == 0.0f) ? 0.0f : std::fmod(a, b);
            ctx.stack.push_back(float_to_bits(r));
        } else if (op == 0x4D) {
            if (ctx.stack.size() >= 4) {
                std::swap(ctx.stack[ctx.stack.size() - 1], ctx.stack[ctx.stack.size() - 2]);
                std::swap(ctx.stack[ctx.stack.size() - 3], ctx.stack[ctx.stack.size() - 4]);
            }
        } else if (op == 0x4E) {
            const float b = bits_to_float(pop_u32(ctx));
            const float a = bits_to_float(pop_u32(ctx));
            ctx.stack.push_back((a < b) ? 0xFFFFFFFFu : ((a > b) ? 1u : 0u));
        } else if (op == 0x51) {
            if (!ctx.stack.empty()) ctx.stack.back() = float_to_bits(static_cast<float>(to_i32(ctx.stack.back())));
        } else if (op == 0x52 || op == 0x53) {
            if (!ctx.stack.empty()) ctx.stack.back() = float_to_bits(bits_to_float(ctx.stack.back()));
        } else if (op == 0x54) {
            ctx.stack.push_back(read_u32(*ctx.data, ctx.pc + 1));
        }
        break;
    case 0x55: {
        // csb.cpp: context = *(stackPointer); stackPointer += 4; currentInstruction += 2*context + 1;
        const std::uint32_t count = pop_u32(ctx, 0);
        ctx.pc = translate_vm_relative_target(ctx, static_cast<std::int32_t>(8u * count), 4);
        return true;
    }
    case 0x56:
        // csb.cpp: pop top into dedicated temp register.
        ctx.reg_56_1 = pop_u32(ctx);
        break;
    case 0x57:
        // csb.cpp stores two temp slots for restore ops.
        ctx.reg_56_1 = pop_u32(ctx);
        ctx.reg_56_2 = peek_u32(ctx);
        break;
    case 0x58:
        ctx.stack.push_back(ctx.reg_56_1);
        break;
    case 0x59:
        ctx.stack.push_back(ctx.reg_56_2);
        ctx.stack.push_back(ctx.reg_56_1);
        break;
    case 0x5A: {
        // csb.cpp: push string_id then push content pointer.
        const std::uint16_t idx = static_cast<std::uint16_t>(imm16);
        std::string text;
        if (ctx.strings && idx < ctx.strings->size()) {
            text = (*ctx.strings)[idx];
        }
        std::uint32_t content_ptr = intern_string(ctx, text);
        ctx.stack.push_back(static_cast<std::uint32_t>(idx));
        ctx.stack.push_back(content_ptr);
        ctx.last_5a_content_ptr = content_ptr;
        break;
    }
    case 0x5B: {
        const std::int32_t v = to_i32(pop_u32(ctx));
        if (v >= 0) {
            ctx.pc += static_cast<std::size_t>(len);
        } else {
            ctx.pc = translate_vm_relative_target(ctx, to_i32(imm32), 8);
        }
        return true;
    }
    case 0x5C: {
        const std::int32_t v = to_i32(pop_u32(ctx));
        if (v < 0) {
            ctx.pc += static_cast<std::size_t>(len);
        } else {
            ctx.pc = translate_vm_relative_target(ctx, to_i32(imm32), 8);
        }
        return true;
    }
    case 0x5D: {
        const std::int32_t v = to_i32(pop_u32(ctx));
        if (v > 0) {
            ctx.pc = translate_vm_relative_target(ctx, to_i32(imm32), 8);
        } else {
            ctx.pc += static_cast<std::size_t>(len);
        }
        return true;
    }
    case 0x5E: {
        const std::int32_t v = to_i32(pop_u32(ctx));
        if (v > 0) {
            ctx.pc += static_cast<std::size_t>(len);
        } else {
            ctx.pc = translate_vm_relative_target(ctx, to_i32(imm32), 8);
        }
        return true;
    }
    case 0x5F: {
        const std::uint32_t lhs = pop_u32(ctx);
        const std::uint32_t rhs = imm32;
        ctx.stack.push_back((lhs < rhs) ? 0xFFFFFFFFu : ((lhs > rhs) ? 1u : 0u));
        break;
    }
    case 0x60: {
        const std::int32_t lhs = to_i32(pop_u32(ctx));
        const std::int32_t rhs = static_cast<std::int32_t>(imm32);
        ctx.stack.push_back((lhs < rhs) ? 0xFFFFFFFFu : ((lhs > rhs) ? 1u : 0u));
        break;
    }
    case 0x61: {
        const std::int32_t id = read_i32(*ctx.data, ctx.pc + 1);
        if (id < 0) {
            std::uint32_t retv = 0;
            int popn = script_execute_function(ctx, id, 0, &retv);
            for (int i = 0; i < popn && !ctx.stack.empty(); ++i) ctx.stack.pop_back();
            if (ctx.exception_flag) return false;
            if (ctx.state != SCRIPT_EXECUTING) {
                ctx.pc += static_cast<std::size_t>(len);
                return false;
            }
            break;
        }
        const std::uint32_t target = script_get_bytecode(ctx, static_cast<std::uint16_t>(id));
        if (enter_script_call(ctx, target, len)) return true;
        break;
    }
    case 0x62: {
        const std::uint16_t dispatch_idx = static_cast<std::uint16_t>(imm32 & 0xFFFFu);
        auto it = ctx.dispatch_table.find(dispatch_idx);
        if (it == ctx.dispatch_table.end() || it->second < 0) {
            runtime_error(ctx, "unbound function");
            return false;
        }
        ++ctx.dispatch_resolve_count;
        const std::uint32_t encoded_id = static_cast<std::uint32_t>(it->second);
        const std::uint32_t target = script_get_data_by_encoded_id(ctx, encoded_id);
        if (target == 0 || !ctx.data || target >= ctx.data->size()) {
            runtime_error(ctx, "unbound function");
            return false;
        }
        if (enter_script_call(ctx, target, len)) return true;
        break;
    }
    case 0x63: {
        const std::int32_t idx = static_cast<std::int32_t>(imm32);
        if (idx >= 0) {
            ctx.stack.push_back(ctx.globals[static_cast<std::uint32_t>(idx) & 0xFFFFu]);
        } else {
            const std::uint32_t key = 0xF0000000u + static_cast<std::uint32_t>(-idx - 1);
            ctx.stack.push_back(ctx.memory[key]);
        }
        break;
    }
    case 0x64: {
        const std::int32_t idx = static_cast<std::int32_t>(imm32);
        const std::uint32_t v = pop_u32(ctx);
        if (idx >= 0) {
            ctx.globals[static_cast<std::uint32_t>(idx) & 0xFFFFu] = v;
        } else {
            const std::uint32_t key = 0xF0000000u + static_cast<std::uint32_t>(-idx - 1);
            ctx.memory[key] = v;
        }
        break;
    }
    case 0x65:
        if (!ctx.stack.empty()) ctx.stack.back() = to_u32(static_cast<std::int64_t>(ctx.stack.back()) + static_cast<std::int32_t>(imm32));
        break;
    case 0x66:
        if (!ctx.stack.empty()) ctx.stack.back() = to_u32(static_cast<std::int64_t>(ctx.stack.back()) - static_cast<std::int32_t>(imm32));
        break;
    case 0x67: {
        if (!ctx.stack.empty()) {
            const float diff = bits_to_float(ctx.stack.back()) - bits_to_float(imm32);
            if (diff == 0.0f) ctx.stack.back() = 0u;
            else ctx.stack.back() = (diff > 0.0f) ? 1u : 0xFFFFFFFFu;
        }
        break;
    }
    case 0x68:
        if (!ctx.stack.empty()) ctx.stack.back() = float_to_bits(bits_to_float(ctx.stack.back()) + bits_to_float(imm32));
        break;
    case 0x69:
        if (!ctx.stack.empty()) ctx.stack.back() = float_to_bits(bits_to_float(ctx.stack.back()) - bits_to_float(imm32));
        break;
    case 0x6A:
        if (!ctx.stack.empty()) ctx.stack.back() = to_u32(static_cast<std::uint64_t>(ctx.stack.back()) * static_cast<std::uint64_t>(imm32));
        break;
    case 0x6B:
        if (!ctx.stack.empty()) ctx.stack.back() = float_to_bits(bits_to_float(ctx.stack.back()) * bits_to_float(imm32));
        break;
    case 0x6C:
        break;
    case 0x6D: {
        const std::uint32_t resource_id = read_u32(*ctx.data, ctx.pc + 1);
        const std::int32_t callback = read_i32(*ctx.data, ctx.pc + 5);
        const std::uint32_t handle = script_load_resource_by_id(ctx, resource_id);
        bool callback_exception = false;
        bool callback_non_exec = false;
        if (callback != 0) {
            std::uint32_t retv = 0;
            int popn = script_execute_function(ctx, callback, handle, &retv);
            for (int i = 0; i < popn && !ctx.stack.empty(); ++i) ctx.stack.pop_back();
            callback_exception = ctx.exception_flag;
            callback_non_exec = (ctx.state != SCRIPT_EXECUTING);
        }
        const std::uint32_t handle_ref = pop_u32(ctx);
        if (handle_ref != 0) write_mem32(ctx, handle_ref, handle);
        if (callback_exception) return false;
        if (callback_non_exec) {
            const ResourceDescriptor* d = get_resource_descriptor(ctx, resource_id);
            release_resource_handle(ctx, handle, d ? d->release_kind_free : 0);
            if (handle_ref != 0) write_mem32(ctx, handle_ref, 0);
            ctx.pc += static_cast<std::size_t>(len);
            return false;
        }
        break;
    }
    case 0x6E:
    {
        // FREE_RESOURCE: pop handle pointer, release pointed handle by descriptor.
        const std::uint32_t resource_id = imm32;
        const std::uint32_t handle_ref = pop_u32(ctx);
        if (handle_ref != 0) {
            const std::uint32_t handle = read_mem32(ctx, handle_ref);
            if (handle != 0) {
                const ResourceDescriptor* d = get_resource_descriptor(ctx, resource_id);
                const std::uint32_t kind = d ? d->release_kind_free : 0;
                release_resource_handle(ctx, handle, kind);
                write_mem32(ctx, handle_ref, 0);
            }
        }
        break;
    }
    case 0x6F: {
        auto it_local = ctx.locals.find(imm16);
        ctx.reg_6f = (it_local == ctx.locals.end()) ? 0u : it_local->second;
        ctx.locals[imm16] = 0;
        break;
    }
    case 0x70: {
        ctx.locals[imm16] = ctx.reg_6f;
        ctx.reg_6f = 0;
        break;
    }
    case 0x71: {
        const std::size_t slot = (imm16 < ctx.stack.size()) ? (ctx.stack.size() - 1 - imm16) : static_cast<std::size_t>(-1);
        if (slot < ctx.stack.size()) {
            const std::uint16_t local_off = static_cast<std::uint16_t>(ctx.stack[slot] & 0xFFFFu);
            auto it_local = ctx.locals.find(local_off);
            ctx.stack[slot] = (it_local == ctx.locals.end()) ? 0u : it_local->second;
            ctx.locals[local_off] = 0;
        }
        break;
    }
    case 0x72: {
        // RESOURCE_HANDLE_ASSIGN: release old destination handle, then assign source handle.
        const std::uint32_t resource_id = imm32;
        const std::uint32_t dest_ref = pop_u32(ctx);
        const std::uint32_t src_handle = peek_u32(ctx);
        if (dest_ref != 0) {
            const ResourceDescriptor* d = get_resource_descriptor(ctx, resource_id);
            const std::uint32_t old_handle = read_mem32(ctx, dest_ref);
            if (old_handle != 0) {
                release_resource_handle(ctx, old_handle, d ? d->release_kind_assign_old : 0);
            }
            if (src_handle != 0) {
                auto rc = ctx.resource_refcount.find(src_handle);
                if (rc != ctx.resource_refcount.end()) ++rc->second;
            }
            write_mem32(ctx, dest_ref, src_handle);
        }
        break;
    }
    case 0x73:
        if (peek_u32(ctx) == 0) {
            runtime_error(ctx, "null pointer");
            return false;
        }
        break;
    case 0x74:
        if (!ctx.stack.empty()) ctx.stack.back() = read_mem32(ctx, ctx.stack.back()) & 0xFFu;
        break;
    case 0x75:
        if (!ctx.stack.empty()) ctx.stack.back() = read_mem32(ctx, ctx.stack.back()) & 0xFFFFu;
        break;
    case 0x76: {
        const std::size_t slot = (imm16 < ctx.stack.size()) ? (ctx.stack.size() - 1 - imm16) : static_cast<std::size_t>(-1);
        if (slot < ctx.stack.size()) {
            const std::uint16_t local_off = static_cast<std::uint16_t>(ctx.stack[slot] & 0xFFFFu);
            auto it_local = ctx.locals.find(local_off);
            ctx.stack[slot] = (it_local == ctx.locals.end()) ? 0u : it_local->second;
        }
        break;
    }
    case 0x77: {
        const std::size_t slot = (imm16 < ctx.stack.size()) ? (ctx.stack.size() - 1 - imm16) : static_cast<std::size_t>(-1);
        if (slot < ctx.stack.size()) {
            const std::uint16_t local_off = static_cast<std::uint16_t>(ctx.stack[slot] & 0xFFFFu);
            ctx.stack[slot] = make_local_addr(local_off);
        }
        break;
    }
    case 0x78:
        // Rotate top-3: [a,b,c] -> [b,c,a]
        if (ctx.stack.size() >= 3) {
            const std::size_t i0 = ctx.stack.size() - 1;
            const std::size_t i1 = ctx.stack.size() - 2;
            const std::size_t i2 = ctx.stack.size() - 3;
            const std::uint32_t a = ctx.stack[i0];
            const std::uint32_t b = ctx.stack[i1];
            const std::uint32_t c = ctx.stack[i2];
            ctx.stack[i0] = b;
            ctx.stack[i1] = c;
            ctx.stack[i2] = a;
        }
        break;
    case 0x79:
        // Rotate top-3 inverse: [a,b,c] -> [c,a,b]
        if (ctx.stack.size() >= 3) {
            const std::size_t i0 = ctx.stack.size() - 1;
            const std::size_t i1 = ctx.stack.size() - 2;
            const std::size_t i2 = ctx.stack.size() - 3;
            const std::uint32_t a = ctx.stack[i0];
            const std::uint32_t b = ctx.stack[i1];
            const std::uint32_t c = ctx.stack[i2];
            ctx.stack[i0] = c;
            ctx.stack[i1] = a;
            ctx.stack[i2] = b;
        }
        break;
    case 0x7A:
        if (imm32 == 0xFFFFFFFFu) {
            ctx.stack.push_back(0xFFFFFFFFu);
        } else {
            const ResourceDescriptor* d = get_resource_descriptor(ctx, imm32);
            ctx.stack.push_back(d ? d->load_ptr : (0x70000000u | (imm32 & 0xFFFFu)));
        }
        break;
    default:
        break;
    }

    ctx.pc += static_cast<std::size_t>(len);
    return true;
}

static void script_prepare_execution(ExecutionContext& ctx, std::size_t entry, bool preserve_environment = false) {
    ctx.entry = entry;
    ctx.pc = entry;
    ctx.state = SCRIPT_READY;
    ctx.execution_level = 0;
    ctx.steps = 0;
    ctx.pending_argc = 0;
    ctx.executing_flag = false;
    ctx.interrupt_flag = false;
    ctx.exception_flag = false;
    ctx.exception_message.clear();
    ctx.call_return_pc.clear();
    ctx.call_function_entry.clear();
    ctx.frame_stack_size.clear();
    ctx.stack.clear();
    if (ctx.events) ctx.events->clear();
    ctx.current_function_entry = static_cast<std::uint32_t>(entry);
    // Script_PrepareExecution leaves bootstrap frame state; keep local[1] addressable.
    ctx.stack.push_back(0);
    ctx.frame_stack_size.push_back(1);
    ctx.locals.clear();
    if (!preserve_environment) {
        ctx.memory.clear();
        ctx.globals.clear();
        ctx.heap_allocations.clear();
        ctx.string_heap.clear();
        ctx.dispatch_table.clear();
        ctx.resource_descriptors.clear();
        ctx.resource_handle_type.clear();
        ctx.resource_refcount.clear();
        ctx.heap_next = 0x01000000u;
        ctx.string_next = 0x51000000u;
        ctx.dispatch_table_base = 0;
        ctx.dispatch_table_from_binary = false;
        ctx.script_slot_id = 0xFFFFFFFFu;
    }
    ctx.dispatch_resolve_count = 0;
    ctx.resource_alloc_count = 0;
    ctx.resource_release_count = 0;
    ctx.host_api_call_count = 0;
    ctx.host_api_error_count = 0;
}

static RuntimeResult script_execute(ExecutionContext& ctx) {
    RuntimeResult out;
    if (!ctx.data || ctx.data->empty()) {
        out.result_code = -1;
        out.final_state = SCRIPT_EXCEPTION;
        out.exception = "empty script data";
        out.final_pc = static_cast<std::uint32_t>(ctx.pc);
        out.last_opcode_offset = ctx.last_opcode_offset;
        out.last_opcode = ctx.last_opcode;
        return out;
    }
    if (ctx.state != SCRIPT_INITIALIZED && ctx.state != SCRIPT_READY) {
        out.result_code = -1;
        out.final_state = ctx.state;
        out.final_pc = static_cast<std::uint32_t>(ctx.pc);
        out.last_opcode_offset = ctx.last_opcode_offset;
        out.last_opcode = ctx.last_opcode;
        return out;
    }

    ctx.state = SCRIPT_READY;
    while (!ctx.executing_flag) {
        if (ctx.state != SCRIPT_READY) break;
        ctx.state = SCRIPT_EXECUTING;
        while (ctx.state == SCRIPT_EXECUTING) {
            if (!vm_execute_step(ctx)) break;
            if (ctx.state == SCRIPT_COMPLETED || ctx.state == SCRIPT_PAUSED) break;
        }
    }

    if (ctx.exception_flag) {
        ctx.exception_flag = false;
        ctx.state = SCRIPT_EXCEPTION;
        out.result_code = 2;
        out.final_state = ctx.state;
        out.exception = ctx.exception_message;
        out.instruction_count = ctx.steps;
        out.final_pc = static_cast<std::uint32_t>(ctx.pc);
        out.last_opcode_offset = ctx.last_opcode_offset;
        out.last_opcode = ctx.last_opcode;
        return out;
    }

    if (ctx.state == SCRIPT_READY) out.result_code = 1;
    else if (ctx.state == SCRIPT_COMPLETED) out.result_code = 0;
    else if (ctx.state == SCRIPT_PAUSED) out.result_code = 3;
    else out.result_code = -1;

    out.final_state = ctx.state;
    out.instruction_count = ctx.steps;
    out.final_pc = static_cast<std::uint32_t>(ctx.pc);
    out.last_opcode_offset = ctx.last_opcode_offset;
    out.last_opcode = ctx.last_opcode;
    return out;
}

static RuntimeResult script_execute_controller(ExecutionContext& ctx, int execution_mode) {
    RuntimeResult out;
    if (execution_mode < 0 || execution_mode >= 2) {
        out.result_code = -5;
        out.final_state = ctx.state;
        out.final_pc = static_cast<std::uint32_t>(ctx.pc);
        out.last_opcode_offset = ctx.last_opcode_offset;
        out.last_opcode = ctx.last_opcode;
        return out;
    }
    if (!ctx.data || ctx.data->empty()) {
        out.result_code = -1;
        out.final_state = SCRIPT_EXCEPTION;
        out.exception = "script data not loaded";
        out.final_pc = static_cast<std::uint32_t>(ctx.pc);
        out.last_opcode_offset = ctx.last_opcode_offset;
        out.last_opcode = ctx.last_opcode;
        return out;
    }

    ctx.state = SCRIPT_READY;
    if (execution_mode == 0) {
        out = script_execute(ctx);
    } else {
        if (ctx.state == SCRIPT_READY) {
            ctx.state = SCRIPT_EXECUTING;
            if (!vm_execute_step(ctx) && ctx.state == SCRIPT_EXECUTING) ctx.state = SCRIPT_READY;
        }
        out.final_state = ctx.state;
        out.instruction_count = ctx.steps;
        out.final_pc = static_cast<std::uint32_t>(ctx.pc);
        if (ctx.exception_flag) {
            ctx.state = SCRIPT_EXCEPTION;
            out.result_code = 2;
            out.exception = ctx.exception_message;
        } else if (ctx.state == SCRIPT_COMPLETED) {
            out.result_code = 0;
        } else if (ctx.state == SCRIPT_PAUSED) {
            out.result_code = 3;
        } else if (ctx.state == SCRIPT_READY) {
            out.result_code = 1;
        } else {
            out.result_code = -1;
        }
        out.last_opcode_offset = ctx.last_opcode_offset;
        out.last_opcode = ctx.last_opcode;
    }
    return out;
}

static std::string decode_one(
    const std::vector<std::uint8_t>& data,
    std::uint32_t pc,
    int len,
    const std::vector<std::string>& strings,
    std::set<std::uint32_t>& targets) {
    (void)targets;
    const std::uint8_t op = data[pc];
    std::ostringstream out;
    out << opcode_name(op);

    if (op == 0x02 && len >= 8) {
        const std::uint32_t v = read_u32(data, pc + 1);
        out << " " << format_arg(v, strings);
    } else if (op == 0x5A && len >= 6) {
        const std::uint16_t idx = read_u16(data, pc + 1);
        out << " str_idx:" << idx;
        if (idx < strings.size()) out << " \"" << strings[idx] << "\"";
    } else if (op == 0x61 && len >= 8) {
        const std::int32_t id = read_i32(data, pc + 1);
        const auto& names = api_name_map();
        auto it = names.find(id);
        out << " " << id << " (" << (it == names.end() ? ("api_" + std::to_string(id)) : it->second) << ")";
    } else if (op == 0x62 && len >= 8) {
        const std::uint32_t raw = read_u32(data, pc + 1);
        out << " dispatch_idx=0x" << std::hex << std::uppercase << (raw & 0xFFFFu)
            << " raw=0x" << raw << std::dec;
    } else if ((op == 0x5B || op == 0x5C || op == 0x5D || op == 0x5E || op == 0x5F || op == 0x60
             || op == 0x63 || op == 0x64 || op == 0x65 || op == 0x66 || op == 0x67 || op == 0x68
             || op == 0x69 || op == 0x6A || op == 0x6B) && len >= 8) {
        out << " imm=0x" << std::hex << std::uppercase << read_u32(data, pc + 1) << std::dec;
    } else if (op == 0x6E && len >= 8) {
        out << " resource_id=" << read_u32(data, pc + 1);
    } else if ((op == 0x6F || op == 0x70 || op == 0x71 || op == 0x76 || op == 0x77) && len >= 6) {
        out << " off=" << read_u16(data, pc + 1);
    } else if ((op == 0x72 || op == 0x7A) && len >= 8) {
        out << " id=" << read_u32(data, pc + 1);
    } else if ((op == 0x73 || op == 0x74 || op == 0x75) && len >= 4) {
        out << " (stack)";
    } else if (op == 0x00 && len >= 6) {
        out << " n=" << read_u16(data, pc + 1);
    } else if (op == 0x01 && len >= 6) {
        out << " n=" << read_u16(data, pc + 1);
    } else if (op == 0x55 && len >= 4) {
        out << " argc=" << read_u32(data, pc + 1);
    } else if (len >= 8) {
        out << " 0x" << std::hex << std::uppercase << read_u32(data, pc + 1) << std::dec;
    } else if (len >= 6) {
        out << " 0x" << std::hex << std::uppercase << read_u16(data, pc + 1) << std::dec;
    }
    return out.str();
}

static int run_trace(
    const fs::path& csb,
    const std::string& function_name,
    std::uint32_t max_steps,
    const fs::path& out_json,
    bool boot_prepass,
    std::uint32_t boot_prepass_steps) {

    std::vector<std::uint8_t> data;
    if (!read_file_bytes(csb, data)) {
        std::cerr << "failed to read file: " << csb.string() << "\n";
        return 2;
    }

    auto funcs = parse_function_table(data);
    if (funcs.empty()) {
        std::cerr << "no strict function records found\n";
        return 3;
    }

    const std::uint32_t boot_entry = funcs.front().entry_offset;
    std::uint32_t target_entry = boot_entry;
    std::string picked = funcs.front().name;
    if (!function_name.empty()) {
        bool found = false;
        for (const auto& f : funcs) {
            if (f.name == function_name) {
                target_entry = f.entry_offset;
                picked = f.name;
                found = true;
                break;
            }
        }
        if (!found) {
            std::cerr << "function not found: " << function_name << "\n";
            return 4;
        }
    }

    auto runtime_strings = parse_csb_string_table(data);
    const auto& names = api_name_map();
    std::vector<Event> events;
    DefaultHostApiAdapter default_host_api;

    ExecutionContext ctx;
    ctx.data = &data;
    ctx.strings = &runtime_strings;
    ctx.api_names = &names;
    ctx.funcs = &funcs;
    ctx.events = &events;
    ctx.host_api = &default_host_api;
    ctx.max_steps = max_steps;
    ctx.state = SCRIPT_INITIALIZED;
    RuntimeResult boot_prepass_result;
    bool boot_prepass_ran = false;

    script_prepare_execution(ctx, boot_entry);
    build_dispatch_table(ctx);
    build_resource_descriptors(ctx);

    if (boot_prepass && !function_name.empty() && target_entry != boot_entry) {
        boot_prepass_ran = true;
        ctx.max_steps = boot_prepass_steps == 0 ? max_steps : boot_prepass_steps;
        boot_prepass_result = script_execute_controller(ctx, 0);
        ctx.max_steps = max_steps;
        script_prepare_execution(ctx, target_entry, true);
    } else {
        // Default CLI behavior follows the script boot entry.
        // When a specific function is requested, start from that strict function-table entry.
        script_prepare_execution(ctx, function_name.empty() ? boot_entry : target_entry);
    }

    RuntimeResult exec = script_execute_controller(ctx, 0);

    std::ostringstream json;
    json << "{\n";
    json << "  \"file\": \"" << json_escape(csb.string()) << "\",\n";
    json << "  \"function\": \"" << json_escape(picked) << "\",\n";
    json << "  \"boot_entry_offset\": " << boot_entry << ",\n";
    json << "  \"target_entry_offset\": " << target_entry << ",\n";
    json << "  \"boot_prepass\": " << (boot_prepass_ran ? "true" : "false") << ",\n";
    if (boot_prepass_ran) {
        json << "  \"boot_prepass_result\": {"
             << "\"result_code\": " << boot_prepass_result.result_code
             << ", \"final_state\": " << boot_prepass_result.final_state
             << ", \"instruction_count\": " << boot_prepass_result.instruction_count
             << ", \"final_pc\": " << boot_prepass_result.final_pc
             << ", \"exception\": \"" << json_escape(boot_prepass_result.exception) << "\"},\n";
    }
    json << "  \"max_steps\": " << max_steps << ",\n";
    json << "  \"dispatch_table_size\": " << ctx.dispatch_table.size() << ",\n";
    json << "  \"dispatch_table_from_binary\": " << (ctx.dispatch_table_from_binary ? "true" : "false") << ",\n";
    json << "  \"dispatch_table_base\": " << ctx.dispatch_table_base << ",\n";
    json << "  \"dispatch_resolve_count\": " << ctx.dispatch_resolve_count << ",\n";
    json << "  \"resource_alloc_count\": " << ctx.resource_alloc_count << ",\n";
    json << "  \"resource_release_count\": " << ctx.resource_release_count << ",\n";
    json << "  \"host_api_call_count\": " << ctx.host_api_call_count << ",\n";
    json << "  \"host_api_error_count\": " << ctx.host_api_error_count << ",\n";
    json << "  \"instruction_count\": " << exec.instruction_count << ",\n";
    json << "  \"final_pc\": " << exec.final_pc << ",\n";
    json << "  \"last_opcode_offset\": " << exec.last_opcode_offset << ",\n";
    json << "  \"last_opcode\": " << static_cast<int>(exec.last_opcode) << ",\n";
    json << "  \"last_opcode_name\": \"" << json_escape(opcode_name(exec.last_opcode)) << "\",\n";
    json << "  \"result_code\": " << exec.result_code << ",\n";
    json << "  \"final_state\": " << exec.final_state << ",\n";
    json << "  \"exception\": \"" << json_escape(exec.exception) << "\",\n";
    json << "  \"runtime_strings\": [";
    for (std::size_t i = 0; i < runtime_strings.size(); ++i) {
        if (i) json << ", ";
        json << "\"" << json_escape(runtime_strings[i]) << "\"";
    }
    json << "],\n";
    json << "  \"events\": [\n";
    for (std::size_t i = 0; i < events.size(); ++i) {
        const auto& e = events[i];
        json << "    {\"step\": " << e.step
             << ", \"offset\": " << e.offset
             << ", \"opcode\": " << static_cast<int>(e.opcode)
             << ", \"api_id\": " << e.api_id
             << ", \"api_name\": \"" << json_escape(e.api_name) << "\""
             << ", \"implemented\": " << (e.implemented ? "true" : "false")
             << ", \"stack_snapshot\": [";
        for (std::size_t j = 0; j < e.args.size(); ++j) {
            if (j) json << ", ";
            json << "\"" << json_escape(e.args[j]) << "\"";
        }
        json << "], \"args\": [";
        for (std::size_t j = 0; j < e.args.size(); ++j) {
            if (j) json << ", ";
            json << "\"" << json_escape(e.args[j]) << "\"";
        }
        json << "], \"inferred_strings\": [";
        for (std::size_t j = 0; j < e.inferred_strings.size(); ++j) {
            if (j) json << ", ";
            json << "\"" << json_escape(e.inferred_strings[j]) << "\"";
        }
        json << "]}";
        if (i + 1 != events.size()) json << ",";
        json << "\n";
    }
    json << "  ]\n";
    json << "}\n";

    if (!out_json.empty()) {
        std::ofstream f(out_json, std::ios::binary);
        f << json.str();
    } else {
        std::cout << json.str();
    }
    return 0;
}

static int disasm(
    const fs::path& csb,
    const std::string& function_name,
    std::uint32_t max_instructions,
    const fs::path& out_file) {
    std::vector<std::uint8_t> data;
    if (!read_file_bytes(csb, data)) {
        std::cerr << "failed to read file: " << csb.string() << "\n";
        return 2;
    }
    auto funcs = parse_function_table(data);
    if (funcs.empty()) {
        std::cerr << "no strict function records found\n";
        return 3;
    }
    auto strings = parse_csb_string_table(data);

    std::vector<FunctionInfo> selected;
    if (function_name.empty()) {
        selected = funcs;
    } else {
        for (const auto& f : funcs) {
            if (f.name == function_name) {
                selected.push_back(f);
                break;
            }
        }
        if (selected.empty()) {
            std::cerr << "function not found: " << function_name << "\n";
            return 4;
        }
    }

    std::ostringstream out;
    out << "PAL4 Script Disasm\n";
    out << "file: " << csb.string() << "\n";
    out << "function_count: " << selected.size() << "\n\n";

    for (std::size_t fi = 0; fi < selected.size(); ++fi) {
        const auto& f = selected[fi];
        const std::uint32_t func_end = f.entry_offset + f.bytecode_compact_size;

        struct Row {
            std::uint32_t off = 0;
            std::string text;
        };
        std::vector<Row> rows;
        std::set<std::uint32_t> targets;
        std::size_t pc = f.entry_offset;
        std::uint32_t count = 0;
        for (; pc < data.size() && pc < func_end && count < max_instructions; ++count) {
            const std::uint8_t op = data[pc];
            const int len = opcode_len(op, data, pc);
            if (len <= 0 || pc + static_cast<std::size_t>(len) > data.size()) break;
            rows.push_back(Row{static_cast<std::uint32_t>(pc), decode_one(data, static_cast<std::uint32_t>(pc), len, strings, targets)});
            pc += static_cast<std::size_t>(len);
        }

        out << "function " << f.name
            << " (entry=" << f.entry_offset
            << ", vm_bytes=" << f.entry_hint
            << ", compact_bytes=" << f.bytecode_compact_size
            << ", record_offset=" << f.offset
            << ")\n";
        for (const auto& r : rows) {
            if (targets.find(r.off) != targets.end()) {
                out << format_target(r.off) << ":\n";
            }
            out << "  [" << std::setw(6) << std::setfill('0') << r.off << "] " << r.text << "\n";
        }
        out << "\n";
        if (fi + 1 == selected.size()) break;
    }

    if (!out_file.empty()) {
        std::ofstream f(out_file, std::ios::binary);
        f << out.str();
    } else {
        std::cout << out.str();
    }
    return 0;
}

static int list_functions(const fs::path& csb) {
    std::vector<std::uint8_t> data;
    if (!read_file_bytes(csb, data)) {
        std::cerr << "failed to read file: " << csb.string() << "\n";
        return 2;
    }
    auto funcs = parse_function_table(data);
    std::cout << "{\n  \"functions\": [\n";
    for (std::size_t i = 0; i < funcs.size(); ++i) {
        const auto& f = funcs[i];
        std::cout << "    {\"function_id\": " << f.function_id
                  << ", \"name\": \"" << json_escape(f.name) << "\", \"offset\": " << f.offset
                  << ", \"entry_offset\": " << f.entry_offset
                  << ", \"bytecode_vm_bytes\": " << f.entry_hint
                  << ", \"bytecode_compact_size\": " << f.bytecode_compact_size << "}";
        if (i + 1 != funcs.size()) std::cout << ",";
        std::cout << "\n";
    }
    std::cout << "  ]\n}\n";
    return 0;
}

static int probe(const fs::path& csb) {
    std::vector<std::uint8_t> data;
    if (!read_file_bytes(csb, data)) {
        std::cerr << "failed to read file: " << csb.string() << "\n";
        return 2;
    }
    auto funcs = parse_function_table(data);
    auto runtime_strings = parse_csb_string_table(data);
    const InfoStringTable info_table = parse_info_string_table(csb);
    const std::uint32_t header_size_minus_4 = read_u32(data, 0);
    const std::uint32_t header_word_1 = read_u32(data, 4);
    const bool size_minus_4_matches =
        data.size() >= 4 &&
        static_cast<std::uint64_t>(header_size_minus_4) + 4ull == static_cast<std::uint64_t>(data.size());

    std::array<int, 4> vm_size_hist = {0, 0, 0, 0};
    for (int op = 0; op <= 0x7A; ++op) {
        const int len = vm_opcode_len(static_cast<std::uint8_t>(op));
        if (len == 4) vm_size_hist[0]++;
        else if (len == 6) vm_size_hist[1]++;
        else if (len == 8) vm_size_hist[2]++;
        else if (len == 12) vm_size_hist[3]++;
    }
    const CsbLayoutInfo layout = probe_csb_layout(data);
    std::vector<std::string> effective_identifiers;
    if (info_table.ok) {
        effective_identifiers.reserve(info_table.entries.size());
        for (const auto& e : info_table.entries) effective_identifiers.push_back(e.value);
    } else {
        effective_identifiers = layout.string_identifiers;
    }

    std::cout << "{\"file_size\": " << data.size()
              << ", \"header_size_minus_4\": " << header_size_minus_4
              << ", \"header_word_1\": " << header_word_1
              << ", \"header_size_check\": " << (size_minus_4_matches ? "true" : "false")
              << ", \"function_table_source\": \"complex_function_records\""
              << ", \"vm_opcode_lengths\": [4, 6, 8, 12]"
              << ", \"vm_opcode_length_histogram\": {\"4\": " << vm_size_hist[0]
              << ", \"6\": " << vm_size_hist[1]
              << ", \"8\": " << vm_size_hist[2]
              << ", \"12\": " << vm_size_hist[3] << "}"
              << ", \"function_count\": " << funcs.size();
    if (!funcs.empty()) {
        std::cout << ", \"first_function\": \"" << json_escape(funcs.front().name)
                  << "\", \"first_entry\": " << funcs.front().entry_offset;
    }
    std::cout << ", \"runtime_strings\": [";
    for (std::size_t i = 0; i < runtime_strings.size(); ++i) {
        if (i) std::cout << ", ";
        std::cout << "\"" << json_escape(runtime_strings[i]) << "\"";
    }
    std::cout << "]";
    std::cout << ", \"layout_probe\": {\"ok\": " << (layout.ok ? "true" : "false")
              << ", \"error\": \"" << json_escape(layout.error) << "\""
              << ", \"header_size_minus_4\": " << layout.header_size_minus_4
              << ", \"header_word_1\": " << layout.header_word_1
              << ", \"section_method_count\": " << layout.section_method_count
              << ", \"section_string_lookup_count\": " << layout.section_string_lookup_count
              << ", \"section_simple_type_count\": " << layout.section_simple_type_count
              << ", \"section_reference_pool_count\": " << layout.section_reference_pool_count
              << ", \"section_complex_func_count\": " << layout.section_complex_func_count
              << ", \"section_blob_count\": " << layout.section_blob_count
              << ", \"section_module_count\": " << layout.section_module_count
              << ", \"total_typeinfo_count\": " << layout.total_typeinfo_count
              << ", \"total_typeinfo_complex_branch_count\": " << layout.total_typeinfo_complex_branch_count
              << ", \"total_typeinfo_basic_branch_count\": " << layout.total_typeinfo_basic_branch_count
              << ", \"total_typeinfo_array_basic_count\": " << layout.total_typeinfo_array_basic_count
              << ", \"total_typeinfo_optional_wrapper_count\": " << layout.total_typeinfo_optional_wrapper_count
              << ", \"total_typeinfo_reference_flag_count\": " << layout.total_typeinfo_reference_flag_count
              << ", \"total_typeinfo_basic_string_lookup_count\": " << layout.total_typeinfo_basic_string_lookup_count
              << ", \"total_string_reads\": " << layout.total_string_reads
              << ", \"total_simple_type_records\": " << layout.total_simple_type_records
              << ", \"total_complex_records\": " << layout.total_complex_records
              << ", \"total_bytecode_vm_bytes\": " << layout.total_bytecode_vm_bytes
              << ", \"total_bytecode_compact_bytes\": " << layout.total_bytecode_compact_bytes
              << ", \"total_bytecode_instruction_count\": " << layout.total_bytecode_instruction_count
              << ", \"parse_end_offset\": " << layout.parse_end_offset
              << ", \"trailing_bytes\": " << layout.trailing_bytes
              << ", \"debug_first_complex_start\": " << layout.debug_first_complex_start
              << ", \"debug_first_complex_type_end\": " << layout.debug_first_complex_type_end
              << ", \"debug_first_complex_bytecode_len_off\": " << layout.debug_first_complex_bytecode_len_off
              << ", \"debug_first_complex_bytecode_len\": " << layout.debug_first_complex_bytecode_len
              << ", \"blocks\": [";
    for (std::size_t i = 0; i < layout.blocks.size(); ++i) {
        const auto& b = layout.blocks[i];
        if (i) std::cout << ", ";
        std::cout << "{\"name\": \"" << json_escape(b.name)
                  << "\", \"start\": " << b.start
                  << ", \"end\": " << b.end
                  << ", \"count\": " << b.count << "}";
    }
    std::cout << "]";

    std::cout << ", \"method_names\": [";
    for (std::size_t i = 0; i < layout.method_names.size(); ++i) {
        if (i) std::cout << ", ";
        std::cout << "\"" << json_escape(layout.method_names[i]) << "\"";
    }
    std::cout << "]";

    std::cout << ", \"string_identifiers\": [";
    for (std::size_t i = 0; i < effective_identifiers.size(); ++i) {
        if (i) std::cout << ", ";
        std::cout << "\"" << json_escape(effective_identifiers[i]) << "\"";
    }
    std::cout << "]";

    std::cout << ", \"string_identifiers_from_csb\": [";
    for (std::size_t i = 0; i < layout.string_identifiers.size(); ++i) {
        if (i) std::cout << ", ";
        std::cout << "\"" << json_escape(layout.string_identifiers[i]) << "\"";
    }
    std::cout << "]";

    std::cout << ", \"simple_type_names\": [";
    for (std::size_t i = 0; i < layout.simple_type_names.size(); ++i) {
        if (i) std::cout << ", ";
        std::cout << "\"" << json_escape(layout.simple_type_names[i]) << "\"";
    }
    std::cout << "]";

    std::cout << ", \"complex_records\": [";
    for (std::size_t i = 0; i < layout.complex_records.size(); ++i) {
        const auto& r = layout.complex_records[i];
        if (i) std::cout << ", ";
        std::cout << "{\"offset\": " << r.offset
                  << ", \"name\": \"" << json_escape(r.name)
                  << "\", \"bytecode_compact_offset\": " << r.bytecode_compact_offset
                  << ", \"bytecode_compact_size\": " << r.bytecode_compact_size
                  << ", \"field_38_value\": " << r.field_38_value
                  << ", \"typeinfo_count\": " << r.typeinfo_count
                  << ", \"primary_type_summary\": \"" << json_escape(r.primary_type_summary) << "\""
                  << ", \"extra_type_summaries\": [";
        for (std::size_t j = 0; j < r.extra_type_summaries.size(); ++j) {
            if (j) std::cout << ", ";
            std::cout << "\"" << json_escape(r.extra_type_summaries[j]) << "\"";
        }
        std::cout << "]"
                  << ", \"bytecode_vm_bytes\": " << r.bytecode_vm_bytes
                  << ", \"pair_count\": " << r.pair_count
                  << ", \"tail_count\": " << r.tail_count << "}";
    }
    std::cout << "]";

    std::cout << ", \"blob_sizes\": [";
    for (std::size_t i = 0; i < layout.blob_sizes.size(); ++i) {
        if (i) std::cout << ", ";
        std::cout << layout.blob_sizes[i];
    }
    std::cout << "]";

    std::cout << ", \"module_tail_values\": [";
    for (std::size_t i = 0; i < layout.module_tail_values.size(); ++i) {
        if (i) std::cout << ", ";
        std::cout << layout.module_tail_values[i];
    }
    std::cout << "]";

    std::cout << ", \"info_string_table\": {\"ok\": " << (info_table.ok ? "true" : "false")
              << ", \"error\": \"" << json_escape(info_table.error) << "\""
              << ", \"declared_count\": " << info_table.declared_count
              << ", \"parsed_count\": " << info_table.entries.size()
              << ", \"entries\": [";
    for (std::size_t i = 0; i < info_table.entries.size(); ++i) {
        const auto& e = info_table.entries[i];
        if (i) std::cout << ", ";
        std::cout << "{\"index\": " << e.index
                  << ", \"tag\": " << e.tag
                  << ", \"value\": \"" << json_escape(e.value) << "\"}";
    }
    std::cout << "]}";

    std::cout << "}";
    std::cout << "}\n";
    return 0;
}

static int dump_vm_opcode_lengths() {
    std::cout << "{\n";
    std::cout << "  \"source\": \"vm_opcode_len\",\n";
    std::cout << "  \"count\": 256,\n";
    std::cout << "  \"lengths\": [";
    for (int op = 0; op < 256; ++op) {
        if (op) std::cout << ", ";
        std::cout << vm_opcode_len(static_cast<std::uint8_t>(op));
    }
    std::cout << "]\n";
    std::cout << "}\n";
    return 0;
}

static void print_help() {
    std::cout << "pal4_runtime commands:\n";
    std::cout << "  run <csb> [--function-name NAME] [--max-steps N] [--trace FILE] [--boot-prepass] [--boot-prepass-steps N]\n";
    std::cout << "  disasm <csb> [--function-name NAME] [--max-instructions N] [--out FILE]\n";
    std::cout << "  list-functions <csb>\n";
    std::cout << "  probe <csb>\n";
    std::cout << "  vm-opcode-lengths\n";
    std::cout << "  api-name <id>\n";
}

int main(int argc, char** argv) {
    if (argc < 2) {
        print_help();
        return 1;
    }

    std::string cmd = argv[1];
    if (cmd == "vm-opcode-lengths") return dump_vm_opcode_lengths();
    if (cmd == "api-name") {
        if (argc < 3) {
            print_help();
            return 1;
        }
        return print_api_name(argv[2]);
    }

    if (argc < 3) {
        print_help();
        return 1;
    }

    fs::path csb = argv[2];
    if (cmd == "list-functions") return list_functions(csb);
    if (cmd == "probe") return probe(csb);
    if (cmd != "run" && cmd != "disasm") {
        print_help();
        return 1;
    }

    std::string function_name;
    std::uint32_t max_steps = 50000;
    bool boot_prepass = false;
    std::uint32_t boot_prepass_steps = 0;
    fs::path trace;
    std::uint32_t max_instructions = 5000;
    fs::path out_file;
    for (int i = 3; i < argc; ++i) {
        std::string a = argv[i];
        if (a == "--function-name" && i + 1 < argc) {
            function_name = argv[++i];
        } else if (a == "--max-steps" && i + 1 < argc) {
            max_steps = static_cast<std::uint32_t>(std::stoul(argv[++i]));
        } else if (a == "--trace" && i + 1 < argc) {
            trace = argv[++i];
        } else if (a == "--boot-prepass") {
            boot_prepass = true;
        } else if (a == "--boot-prepass-steps" && i + 1 < argc) {
            boot_prepass = true;
            boot_prepass_steps = static_cast<std::uint32_t>(std::stoul(argv[++i]));
        } else if (a == "--max-instructions" && i + 1 < argc) {
            max_instructions = static_cast<std::uint32_t>(std::stoul(argv[++i]));
        } else if (a == "--out" && i + 1 < argc) {
            out_file = argv[++i];
        }
    }

    if (cmd == "disasm") {
        return disasm(csb, function_name, max_instructions, out_file);
    }
    return run_trace(csb, function_name, max_steps, trace, boot_prepass, boot_prepass_steps);
}
