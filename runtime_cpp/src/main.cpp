#include <algorithm>
#include <array>
#include <cctype>
#include <cstdint>
#include <filesystem>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <map>
#include <set>
#include <sstream>
#include <string>
#include <unordered_map>
#include <vector>

#ifdef _WIN32
#include <windows.h>
#endif

namespace fs = std::filesystem;

struct FunctionInfo {
    std::string name;
    std::uint32_t offset = 0;
    std::uint32_t entry_hint = 0;
    std::uint32_t entry_offset = 0;
};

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

static std::uint16_t read_u16(const std::vector<std::uint8_t>& d, std::size_t off) {
    if (off + 2 > d.size()) return 0;
    return static_cast<std::uint16_t>(d[off] | (d[off + 1] << 8));
}

static std::uint32_t read_u32(const std::vector<std::uint8_t>& d, std::size_t off) {
    if (off + 4 > d.size()) return 0;
    return static_cast<std::uint32_t>(d[off] | (d[off + 1] << 8) | (d[off + 2] << 16) | (d[off + 3] << 24));
}

static std::int32_t read_i32(const std::vector<std::uint8_t>& d, std::size_t off) {
    return static_cast<std::int32_t>(read_u32(d, off));
}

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

static bool read_file_bytes(const fs::path& p, std::vector<std::uint8_t>& out) {
    std::ifstream f(p, std::ios::binary);
    if (!f) return false;
    f.seekg(0, std::ios::end);
    std::streamsize n = f.tellg();
    if (n < 0) return false;
    f.seekg(0, std::ios::beg);
    out.resize(static_cast<std::size_t>(n));
    if (n > 0) f.read(reinterpret_cast<char*>(out.data()), n);
    return true;
}

static std::string bytes_to_hex(const std::vector<std::uint8_t>& bytes) {
    std::ostringstream oss;
    oss << "hex:";
    for (std::size_t i = 0; i < bytes.size(); ++i) {
        if (i) oss << ' ';
        oss << std::hex << std::uppercase << std::setw(2) << std::setfill('0')
            << static_cast<int>(bytes[i]);
    }
    return oss.str();
}

static std::string decode_ansi_to_utf8(const std::vector<std::uint8_t>& bytes) {
    if (bytes.empty()) return "";
    bool ascii = true;
    for (auto b : bytes) {
        if (b >= 0x80) {
            ascii = false;
            break;
        }
    }
    if (ascii) {
        return std::string(reinterpret_cast<const char*>(bytes.data()), bytes.size());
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
    return utf8;
#else
    return bytes_to_hex(bytes);
#endif
}

static bool is_name_byte(std::uint8_t b) {
    return (b >= '0' && b <= '9') || (b >= 'A' && b <= 'Z') || (b >= 'a' && b <= 'z') || b == '_';
}

static std::array<int, 0x7B> make_lengths() {
    std::array<int, 0x7B> lens{};
    lens.fill(4);
    for (int op : {0x00,0x01,0x04,0x07,0x08,0x0D,0x5A,0x6F,0x70,0x71,0x76,0x77}) lens[op] = 6;
    for (int op : {0x02,0x0C,0x0E,0x0F,0x10,0x41,0x5B,0x5C,0x5D,0x5E,0x5F,0x60,0x61,0x62,0x63,0x64,0x65,0x66,0x6A,0x6E,0x72,0x73,0x74,0x75,0x78,0x7A}) lens[op] = 8;
    for (int op : {0x42,0x54,0x6D}) lens[op] = 12;
    return lens;
}

static int opcode_len(std::uint8_t op, const std::vector<std::uint8_t>& data, std::size_t off) {
    static const auto lens = make_lengths();
    if (op > 0x7A) return 1;
    if (op == 0x55) {
        std::uint32_t c = read_u32(data, off + 1);
        if (c < 1024) return static_cast<int>(4 + 8 * c);
        return 4;
    }
    return lens[op];
}

static std::vector<std::string> parse_info_strings(const fs::path& csb_path) {
    fs::path info = csb_path;
    info.replace_extension(".info");
    std::vector<std::uint8_t> bytes;
    std::vector<std::string> out;
    if (!read_file_bytes(info, bytes)) return out;
    std::vector<std::uint8_t> cur;
    for (std::uint8_t b : bytes) {
        if (b == 0) {
            if (!cur.empty()) out.push_back(decode_ansi_to_utf8(cur));
            cur.clear();
            continue;
        }
        cur.push_back(b);
    }
    if (!cur.empty()) out.push_back(decode_ansi_to_utf8(cur));
    return out;
}

static std::vector<FunctionInfo> parse_compact_functions(const std::vector<std::uint8_t>& data) {
    std::vector<FunctionInfo> funcs;
    for (std::size_t off = 0; off + 17 < data.size(); ++off) {
        std::uint32_t fid = read_u32(data, off);
        std::uint32_t name_len = read_u32(data, off + 4);
        if (!(fid > 0 && fid < 0x10000 && name_len >= 3 && name_len <= 64)) continue;
        std::size_t name_start = off + 8;
        std::size_t name_end = name_start + name_len;
        if (name_end + 5 > data.size()) continue;
        if (data[name_end] != 0) continue;
        bool ok = true;
        std::string name;
        name.reserve(name_len);
        for (std::size_t i = name_start; i < name_end; ++i) {
            if (!is_name_byte(data[i])) { ok = false; break; }
            name.push_back(static_cast<char>(data[i]));
        }
        if (!ok || name == "string") continue;
        std::uint32_t hint = read_u32(data, name_end + 1);

        auto score_at = [&](std::size_t p) -> int {
            int score = 0;
            std::size_t q = p;
            for (int i = 0; i < 8; ++i) {
                if (q >= data.size()) break;
                std::uint8_t op = data[q];
                int len = opcode_len(op, data, q);
                if (op <= 0x7A && len > 0 && q + static_cast<std::size_t>(len) <= data.size()) {
                    ++score;
                    q += static_cast<std::size_t>(len);
                } else {
                    break;
                }
            }
            return score;
        };

        std::size_t scan_start = std::min<std::size_t>(off, data.size() ? data.size() - 1 : 0);
        std::size_t scan_end = std::min<std::size_t>(data.size(), scan_start + 4096);
        std::uint32_t entry = hint < data.size() ? hint : static_cast<std::uint32_t>(scan_start);
        int best_score = -1;
        for (std::size_t p = scan_start; p < scan_end; ++p) {
            int s = score_at(p);
            if (s > best_score) {
                best_score = s;
                entry = static_cast<std::uint32_t>(p);
            }
        }
        if (best_score <= 0) continue;
        for (std::size_t p = scan_start; p < scan_end; ++p) {
            if (data[p] == 0x07 && score_at(p) >= 4) {
                entry = static_cast<std::uint32_t>(p);
                break;
            }
        }

        FunctionInfo fi;
        fi.name = name;
        fi.offset = static_cast<std::uint32_t>(off);
        fi.entry_hint = hint;
        fi.entry_offset = entry;
        bool exists = false;
        for (const auto& e : funcs) {
            if (e.name == fi.name && e.entry_offset == fi.entry_offset) { exists = true; break; }
        }
        if (!exists) funcs.push_back(fi);
        off = name_end + 4;
    }
    std::sort(funcs.begin(), funcs.end(), [](const FunctionInfo& a, const FunctionInfo& b) {
        if (a.entry_offset != b.entry_offset) return a.entry_offset < b.entry_offset;
        return a.name < b.name;
    });
    return funcs;
}

static std::unordered_map<int, std::string> api_name_map() {
    return {
        {-19, "StringBuffer_CreateWithCString"},
        {-57, "giNewGame"},
        {-65, "giArenaLoad"},
        {-110, "giOpenMovieFlag"},
        {-233, "giPauseUiTimer"},
        {-237, "giScriptMusicPause"},
        {-238, "giScriptMusicResume"},
        {-297, "giPlayMovie"},
    };
}

static bool api_implemented(int id) {
    return id == -19 || id == -297 || id == -237 || id == -238;
}

static std::string opcode_name(std::uint8_t op) {
    switch (op) {
    case 0x00: return "STACK_POPN";
    case 0x01: return "STACK_PUSH_ZERO_N";
    case 0x02: return "PUSH_U32";
    case 0x04: return "NOP_04";
    case 0x07: return "FUNC_PROLOG";
    case 0x55: return "PACK_ARGS";
    case 0x5A: return "PUSH_STR_IDX16";
    case 0x61: return "CALL_EXT";
    case 0x6F: return "JMP16";
    case 0x70: return "JZ16";
    case 0x71: return "JNZ16";
    case 0x72: return "JMP32";
    case 0x73: return "JZ32";
    case 0x74: return "JNZ32";
    case 0x75: return "JEQ32";
    case 0x7A: return "RET";
    default: {
        std::ostringstream oss;
        oss << "OP_0x" << std::hex << std::uppercase << std::setw(2) << std::setfill('0')
            << static_cast<int>(op);
        return oss.str();
    }
    }
}

static std::string format_arg(std::uint32_t v, const std::vector<std::string>& strings) {
    if ((v & 0x80000000u) != 0u) {
        std::uint32_t idx = v & 0x7FFFFFFFu;
        if (idx < strings.size()) return "str_idx:" + std::to_string(idx) + ":" + strings[idx];
        return "str_idx:" + std::to_string(idx);
    }
    if (v < strings.size()) return "str_idx:" + std::to_string(v) + ":" + strings[v];
    std::ostringstream oss;
    oss << "0x" << std::hex << std::uppercase << v;
    return oss.str();
}

static std::string format_target(std::uint32_t t) {
    std::ostringstream oss;
    oss << "L_" << std::setfill('0') << std::setw(6) << t;
    return oss.str();
}

static std::string decode_one(
    const std::vector<std::uint8_t>& data,
    std::uint32_t pc,
    int len,
    const std::vector<std::string>& strings,
    std::set<std::uint32_t>& targets) {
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
        auto names = api_name_map();
        auto it = names.find(id);
        out << " " << id << " (" << (it == names.end() ? ("api_" + std::to_string(id)) : it->second) << ")";
    } else if ((op == 0x6F || op == 0x70 || op == 0x71) && len >= 6) {
        const std::uint32_t t = read_u16(data, pc + 1);
        targets.insert(t);
        out << " -> " << format_target(t);
    } else if ((op == 0x72 || op == 0x73 || op == 0x74 || op == 0x75) && len >= 8) {
        const std::uint32_t t = read_u32(data, pc + 1);
        targets.insert(t);
        out << " -> " << format_target(t);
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
    const fs::path& out_json) {

    std::vector<std::uint8_t> data;
    if (!read_file_bytes(csb, data)) {
        std::cerr << "failed to read file: " << csb.string() << "\n";
        return 2;
    }

    auto funcs = parse_compact_functions(data);
    if (funcs.empty()) {
        std::cerr << "no compact function records found\n";
        return 3;
    }

    std::uint32_t entry = funcs.front().entry_offset;
    std::string picked = funcs.front().name;
    if (!function_name.empty()) {
        bool found = false;
        for (const auto& f : funcs) {
            if (f.name == function_name) {
                entry = f.entry_offset;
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

    auto strings = parse_info_strings(csb);
    auto names = api_name_map();
    std::vector<std::uint32_t> stack;
    std::vector<Event> events;
    std::size_t pc = entry;
    int step = 0;

    for (; step < static_cast<int>(max_steps) && pc < data.size(); ++step) {
        std::uint8_t op = data[pc];
        int len = opcode_len(op, data, pc);
        if (len <= 0 || pc + static_cast<std::size_t>(len) > data.size()) break;

        if (op == 0x00) {
            std::uint16_t n = read_u16(data, pc + 1);
            for (std::uint16_t i = 0; i < n && !stack.empty(); ++i) stack.pop_back();
        } else if (op == 0x01) {
            std::uint16_t n = read_u16(data, pc + 1);
            for (std::uint16_t i = 0; i < n; ++i) stack.push_back(0);
        } else if (op == 0x02) {
            stack.push_back(read_u32(data, pc + 1));
        } else if (op == 0x5A) {
            std::uint16_t idx = read_u16(data, pc + 1);
            stack.push_back(0x80000000u | idx);
        } else if (op == 0x61) {
            std::int32_t id = read_i32(data, pc + 1);
            Event ev;
            ev.step = static_cast<int>(events.size() + 1);
            ev.offset = static_cast<std::uint32_t>(pc);
            ev.opcode = op;
            ev.api_id = id;
            auto it = names.find(id);
            ev.api_name = it == names.end() ? ("api_" + std::to_string(id)) : it->second;
            ev.implemented = api_implemented(id);

            std::size_t n = std::min<std::size_t>(4, stack.size());
            for (std::size_t i = 0; i < n; ++i) {
                std::uint32_t v = stack[stack.size() - n + i];
                ev.args.push_back(format_arg(v, strings));
                if (id == -19 && ((v & 0x80000000u) != 0u || v < strings.size())) {
                    std::string s = format_arg(v, strings);
                    auto p = s.find(':');
                    if (p != std::string::npos) {
                        p = s.find(':', p + 1);
                        if (p != std::string::npos && p + 1 < s.size()) ev.inferred_strings.push_back(s.substr(p + 1));
                    }
                }
            }
            if (id == -19) {
                stack.push_back(0x50000000u + static_cast<std::uint32_t>(events.size()));
            }
            events.push_back(std::move(ev));
        } else if (op == 0x7A) {
            pc += static_cast<std::size_t>(len);
            break;
        }
        pc += static_cast<std::size_t>(len);
    }

    std::ostringstream json;
    json << "{\n";
    json << "  \"file\": \"" << json_escape(csb.string()) << "\",\n";
    json << "  \"function\": \"" << json_escape(picked) << "\",\n";
    json << "  \"entry_offset\": " << entry << ",\n";
    json << "  \"instruction_count\": " << step << ",\n";
    json << "  \"events\": [\n";
    for (std::size_t i = 0; i < events.size(); ++i) {
        const auto& e = events[i];
        json << "    {\"step\": " << e.step
             << ", \"offset\": " << e.offset
             << ", \"opcode\": " << static_cast<int>(e.opcode)
             << ", \"api_id\": " << e.api_id
             << ", \"api_name\": \"" << json_escape(e.api_name) << "\""
             << ", \"implemented\": " << (e.implemented ? "true" : "false")
             << ", \"args\": [";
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
    auto funcs = parse_compact_functions(data);
    if (funcs.empty()) {
        std::cerr << "no compact function records found\n";
        return 3;
    }
    auto strings = parse_info_strings(csb);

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
        std::uint32_t func_end = static_cast<std::uint32_t>(data.size());
        for (const auto& n : funcs) {
            if (n.entry_offset > f.entry_offset) {
                func_end = n.entry_offset;
                break;
            }
        }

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
            if (op == 0x7A) break;
        }

        out << "function " << f.name
            << " (entry=" << f.entry_offset
            << ", hint=" << f.entry_hint
            << ", scan_offset=" << f.offset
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
    auto funcs = parse_compact_functions(data);
    std::cout << "{\n  \"functions\": [\n";
    for (std::size_t i = 0; i < funcs.size(); ++i) {
        const auto& f = funcs[i];
        std::cout << "    {\"name\": \"" << json_escape(f.name) << "\", \"offset\": " << f.offset
                  << ", \"entry_offset\": " << f.entry_offset << "}";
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
    auto funcs = parse_compact_functions(data);
    std::cout << "{\"file_size\": " << data.size() << ", \"function_count\": " << funcs.size();
    if (!funcs.empty()) {
        std::cout << ", \"first_function\": \"" << json_escape(funcs.front().name)
                  << "\", \"first_entry\": " << funcs.front().entry_offset;
    }
    std::cout << "}\n";
    return 0;
}

static void print_help() {
    std::cout << "pal4_runtime commands:\n";
    std::cout << "  run <csb> [--function-name NAME] [--max-steps N] [--trace FILE]\n";
    std::cout << "  disasm <csb> [--function-name NAME] [--max-instructions N] [--out FILE]\n";
    std::cout << "  list-functions <csb>\n";
    std::cout << "  probe <csb>\n";
}

int main(int argc, char** argv) {
    if (argc < 3) {
        print_help();
        return 1;
    }

    std::string cmd = argv[1];
    fs::path csb = argv[2];
    if (cmd == "list-functions") return list_functions(csb);
    if (cmd == "probe") return probe(csb);
    if (cmd != "run" && cmd != "disasm") {
        print_help();
        return 1;
    }

    std::string function_name;
    std::uint32_t max_steps = 50000;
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
        } else if (a == "--max-instructions" && i + 1 < argc) {
            max_instructions = static_cast<std::uint32_t>(std::stoul(argv[++i]));
        } else if (a == "--out" && i + 1 < argc) {
            out_file = argv[++i];
        }
    }

    if (cmd == "disasm") {
        return disasm(csb, function_name, max_instructions, out_file);
    }
    return run_trace(csb, function_name, max_steps, trace);
}
