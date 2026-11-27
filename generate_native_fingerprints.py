"""Emit C++ read guards from the independently extracted instruction data."""
import json
from pathlib import Path
base=Path(__file__).resolve().parent
records=json.loads((base/'internal_action_templates.json').read_text('utf-8'))
macro_profile=json.loads((base/'macro_state_templates.json').read_text('utf-8'))
records+=macro_profile['templates']
lines=['// Generated immutable instruction fingerprints; never executable payloads.','#pragma once','#include <cstdint>']
for item in records:
    raw=bytes.fromhex(item['expected']);mask=bytearray([255])*len(raw)
    for offset,end in item['operands']:mask[offset:offset+4]=bytes(4)
    name=item['name']
    for suffix,values in (('bytes',raw),('mask',mask)):
        lines.append('inline constexpr std::uint8_t '+name+'_'+suffix+'[] = {'+','.join(f'0x{value:02x}' for value in values)+'};')
    lines.append('inline constexpr std::uint16_t '+name+'_rel[][2] = {'+','.join('{'+str(offset)+','+str(end)+'}' for offset,end in item['operands'])+'};')
rvas={item['name']:item['old_rva'] for item in macro_profile['templates']}
lines.append(f"inline constexpr std::uint64_t macro_start_state_rva = {rvas['macro_start_state']};")
lines.append(f"inline constexpr std::uint64_t macro_stop_state_rva = {rvas['macro_stop_state']};")
lines.append(f"inline constexpr std::uint64_t expected_game_image_size = {macro_profile['image_size']};")
(base/'native/internal_action_fingerprints.h').write_text('\n'.join(lines)+'\n',encoding='utf-8')
print({'fingerprints':len(records)})
