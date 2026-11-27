"""Disassemble the observed Macro dispatcher and its immediate disk callees.

Analysis only: never opens a process or invokes the game. Reports instruction
references rather than promoting observed byte differences to macro state.
"""
import argparse
import json
import sys
import struct
from pathlib import Path

BASE = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE.parent / 'hexpyrion-recovery' / 'deps'))
sys.path.insert(0, str(BASE / 'analysis_deps'))
import capstone
import pefile


def axis_control_lookup_from_code(code, rva, image_size):
    """Locate the axis lookup from the reviewed handler's typed input branch."""
    decoder=capstone.Cs(capstone.CS_ARCH_X86,capstone.CS_MODE_64)
    decoder.detail=True
    instructions=list(decoder.disasm(code,rva))
    targets=[]
    for index,ins in enumerate(instructions[:-1]):
        if ins.mnemonic!='mov' or ins.op_str!='byte ptr [rsp + 0x31], 1':continue
        call=instructions[index+1]
        if call.mnemonic=='call' and len(call.operands)==1 and call.operands[0].type==capstone.CS_OP_IMM:
            targets.append(call.operands[0].imm)
    if len(targets)!=1 or not 0<=targets[0]<=image_size-208:
        raise ValueError('Lookup de controles do eixo nao identificado de forma unica.')
    return targets[0]


def weak_control_callback_matches(decoded, registry_rva, *, allow_axis_adapter=False):
    decoded=decoded[:next((i+1 for i,ins in enumerate(decoded) if ins.mnemonic=='ret'),len(decoded))]
    rip_targets={ins.address+ins.size+operand.mem.disp
                 for ins in decoded for operand in ins.operands
                 if operand.type==capstone.CS_OP_MEM and operand.mem.base==capstone.x86.X86_REG_RIP}
    texts={ins.mnemonic+' '+ins.op_str for ins in decoded}
    identity_checks={'mov r10d, dword ptr [rcx + 0x1c]','mov eax, dword ptr [rcx + 0x18]'}
    if not ({registry_rva+16,registry_rva+36}<=rip_targets and identity_checks<=texts):return False
    button={'mov r8, qword ptr [r9 + 0x20]','call r8'}<=texts
    axis=(allow_axis_adapter and
          {'mov r11, rdx','mov r9, rcx','mov rcx, rax','mov rdx, r11',
           'call qword ptr [r9 + 0x20]','cmp dword ptr [r8 + 0x10], r10d',
           'test eax, 0x30200000'}<=texts)
    return button or axis


def observe_input_maps(process, *, next_target_bindings=False, session_fields=False, subscribers=False, input_definition=False, controls=False, control_action_id=184, validated_roots=None, expected_session=None):
    if type(control_action_id) is not int or control_action_id not in (1,2,184):
        raise ValueError("Acao de controle fora do escopo de leitura.")
    if control_action_id!=184 and not controls:
        raise ValueError("Selecao de eixo exige inspecao de controles.")
    from aion.action_bindings import observe_action_bindings
    from aion.input_action_map import read_input_action_map
    from aion.metadata_templates import InstructionTemplate
    from aion.native_metadata import recover_observation
    if validated_roots is None:
        if expected_session is not None:
            raise ValueError('Sessao sem contexto de raizes.')
        records=json.loads((BASE/'metadata_templates.json').read_text('utf-8'))
        templates=tuple(InstructionTemplate(item['name'],item['old_rva'],bytes.fromhex(item['expected']),
                        tuple(tuple(pair) for pair in item['operands']),item['radius']) for item in records)
        roots,_=recover_observation(process,templates,wide=True)
        if roots is None:raise ValueError('Raizes atuais nao validadas.')
    else:
        if not isinstance(expected_session,str) or process.session!=expected_session:
            raise ValueError('Raizes pertencem a outra sessao.')
        from aion.name_pool import inspect_metadata
        roots=dict(validated_roots)
        inspect_metadata(process,roots)
    if session_fields:
        from aion.native_player import observe_player,ObjectRegistry
        from aion.reflection_fields import ReflectionSchema
        player=observe_player(process,roots)
        registry=ObjectRegistry(process,roots);schema=ReflectionSchema(registry,max_bytes=2097152)
        session=registry.object(player['roles']['session']['address'])
        info=registry.class_info(session['class_address'])
        if info['name']!='AionCharSession':raise ValueError('Classe da sessão mudou.')
        fields=schema.own_fields(session['class_address'],info['size'],struct.unpack_from('<Q',info['raw'],80)[0])
        result=[]
        for field in fields:
            entry={'name':field.name,'kind':field.kind,'offset':field.offset,'stride':field.stride,'count':field.count}
            if field.kind=='ObjectProperty' and field.count==1 and field.stride==8:
                try:
                    linked=schema.linked(session,'AionCharSession',field.name)
                    entry['linked_class']=linked['class_name'] if linked else None
                except (ValueError,RuntimeError) as exc:entry['unavailable_reason']=str(exc)
            result.append(entry)
        schema.verify();registry.verify()
        return {'session':process.session,'fields':result,'game_functions_called':False}
    definitions=json.loads((BASE/'internal_action_templates.json').read_text('utf-8'))
    observation=observe_action_bindings(process,roots,definitions,
                                       action_name='Combat_NextTarget' if next_target_bindings else 'Macro')
    if next_target_bindings:
        return observation
    bindings=observation['bindings']
    if len(bindings)!=2 or not all(item.get('native_code_validated') is True for item in bindings):
        raise ValueError('Bindings atuais não validados.')
    method=bindings[0]['method_rva']
    body=process.read(process.base+method,368)
    if controls:
        from aion.input_action_map import read_input_control_map,read_input_route_map
        from aion.native_player import ObjectRegistry,observe_player
        from aion.reflection_fields import ReflectionSchema
        start=method+297+struct.unpack_from('<i',body,293)[0]
        if not 0<=start<=process.image_size-1216:raise ValueError('Rota Started fora da imagem.')
        source=process.read(process.base+start,1216)
        if source[751:755]!=bytes.fromhex('488bcee8') or source[759:765]!=bytes.fromhex('488bd84885c0'):
            raise ValueError('Chamada ao lookup de controles não reconhecida.')
        getter=start+759+struct.unpack_from('<i',source,755)[0]
        if not 0<=getter<=process.image_size-195:raise ValueError('Lookup de controles fora da imagem.')
        decoder=capstone.Cs(capstone.CS_ARCH_X86,capstone.CS_MODE_64);decoder.detail=True
        axis_observation=None
        if control_action_id in (1,2):
            axis_observation=observe_action_bindings(process,roots,definitions,
                action_name='Move_Forward' if control_action_id==1 else 'Move_Right')
            if axis_observation['frame_objects']['input_target']!=observation['frame_objects']['input_target']:
                raise ValueError('Objetos de entrada de botao/eixo nao coincidem.')
            methods={item['method_rva'] for item in axis_observation['bindings'] if item.get('native_code_validated') is True}
            if len(methods)!=1:raise ValueError('Handler de eixo nao validado.')
            axis_method=methods.pop()
            if not 0<=axis_method<=process.image_size-768:raise ValueError('Handler de eixo fora da imagem.')
            getter=axis_control_lookup_from_code(process.read(process.base+axis_method,768),axis_method,process.image_size)
        instructions=list(decoder.disasm(process.read(process.base+getter,208),getter))
        offsets=set()
        for ins in instructions:
            if ins.mnemonic=='add' and ins.op_str.startswith('rcx, ') and len(ins.operands)==2 and ins.operands[1].type==capstone.CS_OP_IMM:
                offsets.add(ins.operands[1].imm)
            if ins.mnemonic=='lea' and len(ins.operands)==2 and ins.operands[0].reg==capstone.x86.X86_REG_RCX:
                operand=ins.operands[1]
                if operand.type==capstone.CS_OP_MEM and operand.mem.base==capstone.x86.X86_REG_RBX and operand.mem.index==0:
                    offsets.add(operand.mem.disp)
        target=observation['frame_objects']['input_target']
        if len(offsets)!=2 or any(not 0<offset<=target['class_size']-80 for offset in offsets):
            raise ValueError('Par de mapas de controles não confirmado pelo lookup.')
        if not any(ins.mnemonic=='shl' and ins.op_str=='rax, 5' for ins in instructions):
            raise ValueError('Stride do mapa de controles não confirmado.')
        route_calls=[ins.operands[0].imm for ins in decoder.disasm(source[:59],start)
                     if ins.mnemonic=='call' and ins.operands[0].type==capstone.CS_OP_IMM]
        if len(route_calls)!=2:raise ValueError('Provedor/lookup de rotas não identificado.')
        provider,route_lookup=route_calls
        for rva in route_calls:
            if not 0<=rva<=process.image_size-256:raise ValueError('Rota fora da imagem.')
        provider_code=process.read(process.base+provider,96)
        locations=[ins.address+ins.size+ins.operands[1].mem.disp for ins in decoder.disasm(provider_code,provider)
                   if ins.mnemonic=='lea' and len(ins.operands)==2 and ins.operands[0].reg==capstone.x86.X86_REG_RBX
                   and ins.operands[1].type==capstone.CS_OP_MEM and ins.operands[1].mem.base==capstone.x86.X86_REG_RIP]
        if len(locations)!=1:raise ValueError('Instância estática de rotas ambígua.')
        route_fields=set();route_data=set()
        route_code=process.read(process.base+route_lookup,256)
        for ins in decoder.disasm(route_code,route_lookup):
            for operand in ins.operands:
                if operand.type==capstone.CS_OP_MEM and operand.mem.base==capstone.x86.X86_REG_RCX and operand.mem.index==0:
                    route_fields.add(operand.mem.disp)
            if ins.mnemonic=='mov' and len(ins.operands)==2 and ins.operands[0].reg==capstone.x86.X86_REG_RDX:
                operand=ins.operands[1]
                if operand.type==capstone.CS_OP_MEM and operand.mem.base==capstone.x86.X86_REG_RCX and operand.mem.index==0:
                    route_data.add(operand.mem.disp)
        route_offsets=[value for value in route_data if value>0 and all(value+relative in route_fields for relative in (8,52,56,72))]
        if len(route_offsets)!=1:raise ValueError('Mapa de rotas não confirmado pelo lookup.')
        routes=read_input_route_map(process.read,process.base+locations[0]+route_offsets[0])
        if control_action_id not in routes:raise ValueError('Rota Macro ausente.')
        rows,row_count,row_capacity=struct.unpack('<Qii',routes[control_action_id])
        if not 0<row_count<=row_capacity<=64:raise ValueError('Array de rotas Macro fora do limite.')
        row_records=process.read(rows,row_count*16);control_ids=set();route_evidence=[]
        for index in range(row_count):
            row,counter=struct.unpack_from('<QQ',row_records,index*16)
            row_data=process.read(row,36)
            references=struct.unpack('<i',process.read(counter+8,4))[0]
            if not 0<references<=1000000:raise ValueError('Referência da rota Macro inválida.')
            if any(value not in (0,1) for value in row_data[24:33]):raise ValueError('Flags da rota Macro não revisadas.')
            control_ids.add(row_data[16]);route_evidence.append({'control_id':row_data[16],'flags':list(row_data[24:33])})
            if process.read(row,36)!=row_data:raise ValueError('Rota Macro mudou durante a leitura.')
        if process.read(rows,row_count*16)!=row_records:raise ValueError('Array de rotas Macro mudou.')
        registry=ObjectRegistry(process,roots)
        maps=[];bound_methods=[]
        for offset in sorted(offsets):
            values=read_input_control_map(process.read,target['address']+offset)
            entries=[]
            for key,value in values.items():
                entry={'key':list(key),'value_hex':value.hex()}
                if key[0] in control_ids and key[1] in (0,1):
                    address=struct.unpack_from('<Q',value)[0]
                    if address:
                        raw=process.read(address,64);vtable=struct.unpack_from('<Q',raw)[0]
                        entry.update(control_address=address,control_prefix_hex=raw.hex())
                        try:
                            object_=registry.object(address)
                            entry['registered_object']={name:object_[name] for name in ('index','serial','class_name')}
                        except (ValueError,RuntimeError) as exc:entry['object_metadata_unavailable']=str(exc)
                        if not process.base<=vtable<=process.base+process.image_size-96:raise ValueError('Vtable de controle fora da imagem.')
                        entry['virtual_methods']=[]
                        for slot in (48,56,64,72,80,88):
                            callback=struct.unpack('<Q',process.read(vtable+slot,8))[0]
                            if not process.base<=callback<=process.base+process.image_size-256:raise ValueError('Método de controle fora da imagem.')
                            code=process.read(callback,256)
                            decoded=list(decoder.disasm(code,callback-process.base))
                            entry['virtual_methods'].append({'slot':slot,'rva':callback-process.base,
                                'instructions':[ins.mnemonic+' '+ins.op_str for ins in decoded]})
                            if slot==88:
                                reviewed=weak_control_callback_matches(decoded,roots['registry_rva'],allow_axis_adapter=control_action_id in (1,2))
                                entry['weak_callback_validated']=reviewed
                                if not reviewed:
                                    if control_action_id==184:
                                        raise ValueError('Resolucao fraca do callback de controle nao confirmada.')
                                    entry['unreviewed_callback']={
                                        'rva':callback-process.base,'code_hex':code.hex(),
                                        'reason':'Axis callback differs from reviewed button callback; owner/handler offsets NOT interpreted.',
                                        'dispatch_approved':False}
                                    continue
                                index,serial=struct.unpack_from('<iI',raw,24)
                                owner=registry.resolve_pair(index,serial)
                                if owner is None:raise ValueError('Owner do callback expirou.')
                                method_address=struct.unpack_from('<Q',raw,32)[0]
                                if not process.base<=method_address<=process.base+process.image_size-1024:
                                    raise ValueError('Handler de controle fora da imagem.')
                                entry['bound_handler']={'owner':{name:owner[name] for name in ('address','index','serial','class_name')},
                                    'owner_is_current_input':all(owner[name]==target[name] for name in ('address','index','serial')),
                                    'method_rva':method_address-process.base,
                                    'instructions':[ins.mnemonic+' '+ins.op_str for ins in decoder.disasm(process.read(method_address,1024),method_address-process.base)]}
                                if control_action_id in (1,2):
                                    entry['bound_handler']['code_hex']=process.read(method_address,1024).hex()
                                    pending=[(method_address-process.base,0)];seen=set();callees=[]
                                    while pending and len(seen)<32:
                                        location,depth=pending.pop(0)
                                        if location in seen:continue
                                        seen.add(location)
                                        if not 0<=location<=process.image_size-1024:continue
                                        try:
                                            body=process.read(process.base+location,1024)
                                            instructions=list(decoder.disasm(body,location))
                                            if depth:
                                                callees.append({'rva':location,'depth':depth,'code_hex':body.hex(),
                                                    'instructions':[ins.mnemonic+' '+ins.op_str for ins in instructions]})
                                            if depth<2:
                                                for ins in instructions:
                                                    if ins.mnemonic=='ret':break
                                                    if ins.mnemonic in ('call','jmp') and len(ins.operands)==1 and ins.operands[0].type==capstone.CS_OP_IMM:
                                                        pending.append((ins.operands[0].imm,depth+1))
                                        except OSError as exc:
                                            callees.append({'rva':location,'depth':depth,'read_error':str(exc)})
                                    entry['bound_handler']['bounded_callees']=callees
                                if key[1]==0 and entry['bound_handler']['owner_is_current_input']:
                                    bound_methods.append(method_address)
                entries.append(entry)
            maps.append({'offset':offset,'entries':entries})
        registry.verify()
        active_candidate=None
        for address in (bound_methods if control_action_id==184 else []):
            decoded=list(decoder.disasm(process.read(address,256),address-process.base))
            writes={0:set(),1:set()};compares=set()
            for ins in decoded:
                if len(ins.operands)!=2:continue
                operand,value=ins.operands
                if operand.type!=capstone.CS_OP_MEM or operand.size!=1 or operand.mem.base!=capstone.x86.X86_REG_RDI or operand.mem.index:
                    continue
                if value.type!=capstone.CS_OP_IMM:continue
                if ins.mnemonic=='cmp' and value.imm==0:compares.add(operand.mem.disp)
                if ins.mnemonic=='mov' and value.imm in writes:writes[value.imm].add(operand.mem.disp)
            flags=compares&writes[0]&writes[1]
            if len(flags)!=1:continue
            flag=flags.pop();player=observe_player(process,roots);schema=ReflectionSchema(registry,max_bytes=1048576)
            session=registry.object(player['roles']['session']['address'])
            system=schema.linked(session,'AionCharSession','PlayerActionSystem')
            texts={ins.mnemonic+' '+ins.op_str for ins in decoded}
            if (system is None or system['class_name']!='PlayerActionSystem' or not 0<flag<system['class_size'] or
                schema.field(session,'AionCharSession','PlayerActionSystem').offset!=64 or
                not {'mov rdi, qword ptr [rax + 0x430]','mov rdi, qword ptr [rdi + 0x40]'}<=texts):
                raise ValueError('Cadeia do candidato de estado não confirmada.')
            raw=schema.read(system['address']+flag,1)
            if raw not in (b'\x00',b'\x01'):raise ValueError('Candidato de estado não é booleano.')
            active_candidate={'system':{name:system[name] for name in ('address','index','serial','class_name')},
                              'offset':flag,'value':bool(raw[0]),'start_handler_rva':address-process.base,
                              'code_and_layout_observed':True,'behavior_verified':False}
            schema.verify()
        after=observe_action_bindings(process,roots,definitions)
        if after['frame_objects']!=observation['frame_objects']:raise ValueError('Objetos de entrada mudaram.')
        if axis_observation is not None:
            after_axis=observe_action_bindings(process,roots,definitions,
                action_name='Move_Forward' if control_action_id==1 else 'Move_Right')
            if after_axis['frame_objects']!=axis_observation['frame_objects']:
                raise ValueError('Objetos do eixo mudaram durante a leitura.')
        return {'session':process.session,'control_lookup_rva':getter,'control_map_kind':'axis' if axis_observation else 'button','maps':maps,('macro_route' if control_action_id==184 else 'action_route'):route_evidence,'active_candidate':active_candidate,
                'action_id':control_action_id,'control_key_origin':'native_macro_route_lookup' if control_action_id==184 else 'native_action_route_lookup',
                'macro_state_validated':False,'game_functions_called':False}
    if input_definition:
        from aion.native_player import observe_player,ObjectRegistry
        from aion.reflection_fields import ReflectionSchema
        from aion.input_action_map import read_input_definition_map
        getter=method+76+struct.unpack_from('<i',body,72)[0]
        if not 0<=getter<=process.image_size-256:raise ValueError('Getter de definição fora da imagem.')
        decoder=capstone.Cs(capstone.CS_ARCH_X86,capstone.CS_MODE_64);decoder.detail=True
        instructions=list(decoder.disasm(process.read(process.base+getter,256),getter))
        fields=set();pointers=set()
        for ins in instructions:
            for operand in ins.operands:
                if operand.type==capstone.CS_OP_MEM and operand.mem.base==capstone.x86.X86_REG_RCX and operand.mem.index==0:
                    fields.add(operand.mem.disp)
            if ins.mnemonic=='mov' and len(ins.operands)==2 and ins.operands[0].reg==capstone.x86.X86_REG_RDX:
                operand=ins.operands[1]
                if operand.type==capstone.CS_OP_MEM and operand.size==8 and operand.mem.base==capstone.x86.X86_REG_RCX and operand.mem.index==0:
                    pointers.add(operand.mem.disp)
        offsets=[offset for offset in pointers if offset>0 and all(offset+relative in fields for relative in (8,52,56,72))]
        if len(offsets)!=1 or not any(ins.mnemonic=='lea' and ins.op_str=='rcx, [rax + rax*8]' for ins in instructions):
            raise ValueError('Layout da definição não confirmado pelo getter.')
        offset=offsets[0];player=observe_player(process,roots);registry=ObjectRegistry(process,roots)
        schema=ReflectionSchema(registry,max_bytes=2097152)
        game=registry.object(player['roles']['game_instance']['address']);system=schema.linked(game,'AionGameInstance','InputSystem')
        if system is None or system['class_name']!='AionInputSystem' or not 0<offset<=system['class_size']-80:
            raise ValueError('Sistema de entrada ou extensão do mapa de definições mudou.')
        maps=read_input_definition_map(process.read,system['address']+offset)
        value=maps.get(184)
        if value is None:raise ValueError('Definição da ação Macro ausente.')
        schema.verify();registry.verify()
        after=observe_action_bindings(process,roots,definitions)
        if after['frame_objects']!=observation['frame_objects']:raise ValueError('Objetos de entrada mudaram.')
        return {'session':process.session,'definition_map_offset':offset,'macro_definition_hex':value.hex(),
                'dispatch_kind_raw':value[8],'macro_state_validated':False,'game_functions_called':False}
    if subscribers:
        from aion.native_player import observe_player,ObjectRegistry
        from aion.reflection_fields import ReflectionSchema
        from aion.input_action_map import read_input_subscription_map
        getter=method+313+struct.unpack_from('<i',body,309)[0]
        if not 0<=getter<=process.image_size-256:raise ValueError('Getter fora da imagem.')
        decoder=capstone.Cs(capstone.CS_ARCH_X86,capstone.CS_MODE_64);decoder.detail=True
        instructions=list(decoder.disasm(process.read(process.base+getter,256),getter))
        offsets=set();fields=set()
        for ins in instructions:
            for operand in ins.operands:
                if operand.type==capstone.CS_OP_MEM:
                    fields.add((operand.mem.base,operand.mem.disp))
            if ins.mnemonic=='lea' and len(ins.operands)==2 and ins.operands[0].reg==capstone.x86.X86_REG_RBX:
                operand=ins.operands[1]
                if operand.type==capstone.CS_OP_MEM and operand.mem.base==capstone.x86.X86_REG_RCX and operand.mem.index==0:
                    offsets.add(operand.mem.disp)
        if len(offsets)!=1:raise ValueError('Base do mapa de callbacks ambígua.')
        offset=offsets.pop()
        required={(capstone.x86.X86_REG_RCX,offset+8),(capstone.x86.X86_REG_RCX,offset+52),
                  (capstone.x86.X86_REG_RBX,0),(capstone.x86.X86_REG_RBX,56),
                  (capstone.x86.X86_REG_RBX,72),(capstone.x86.X86_REG_RAX,40)}
        if not required<=fields or not any(ins.mnemonic=='shl' and ins.op_str=='rcx, 4' for ins in instructions):
            raise ValueError('Layout do mapa de callbacks não confirmado pelo getter.')
        player=observe_player(process,roots);registry=ObjectRegistry(process,roots)
        schema=ReflectionSchema(registry,max_bytes=2097152)
        game=registry.object(player['roles']['game_instance']['address'])
        system=schema.linked(game,'AionGameInstance','InputSystem')
        if system is None or system['class_name']!='AionInputSystem' or not 0<offset<=system['class_size']-80:
            raise ValueError('Sistema de entrada ou extensão do mapa mudou.')
        maps=read_input_subscription_map(process.read,system['address']+offset)
        value=maps.get(184)
        if value is None:raise ValueError('Não há registro de callbacks de Macro.')
        storage,count,capacity=struct.unpack_from('<Qii',value,8)
        if not 0<=count<=capacity<=256:raise ValueError('Lista de callbacks fora do limite.')
        records=schema.read(storage,count*16) if count else b''
        callbacks=[]
        for index in range(count):
            address,active=struct.unpack_from('<QI',records,index*16)
            entry={'index':index,'active':active!=0}
            if active:
                raw=schema.read(address,64);vtable=struct.unpack_from('<Q',raw)[0]
                if not process.base<=vtable<=process.base+process.image_size-104:raise ValueError('Vtable de callback fora da imagem.')
                callback=struct.unpack('<Q',schema.read(vtable+96,8))[0]
                if not process.base<=callback<=process.base+process.image_size-256:raise ValueError('Callback fora da imagem.')
                code=schema.read(callback,256)
                entry.update(delegate_hex=raw.hex(),callback_rva=callback-process.base,
                             instructions=[ins.mnemonic+' '+ins.op_str for ins in decoder.disasm(code,callback-process.base)])
            callbacks.append(entry)
        schema.verify();registry.verify()
        after=observe_action_bindings(process,roots,definitions)
        if after['frame_objects']!=observation['frame_objects']:raise ValueError('Objetos de entrada mudaram.')
        return {'session':process.session,'input_map_offset':offset,'callbacks':callbacks,
                'macro_state_validated':False,'game_functions_called':False}
    # Operand 271 belongs to the reviewed Completed branch of boolean_method.
    helper=method+275+struct.unpack_from('<i',body,271)[0]
    if not 0<=helper<=process.image_size-2048:raise ValueError('Callee fora da imagem.')
    code=process.read(process.base+helper,2048)
    decoder=capstone.Cs(capstone.CS_ARCH_X86,capstone.CS_MODE_64);decoder.detail=True
    fields=set();data_fields=set()
    for ins in decoder.disasm(code,helper):
        for operand in ins.operands:
            if operand.type==capstone.CS_OP_MEM and operand.mem.base==capstone.x86.X86_REG_RDI and operand.mem.index==0:
                fields.add(operand.mem.disp)
        if ins.mnemonic=='mov' and len(ins.operands)==2:
            source=ins.operands[1]
            if source.type==capstone.CS_OP_MEM and source.size==8 and source.mem.base==capstone.x86.X86_REG_RDI and source.mem.index==0:
                data_fields.add(source.mem.disp)
    offsets=sorted(offset for offset in data_fields if offset>0 and
                   all(offset+relative in fields for relative in (8,52,56,72)))
    target=observation['frame_objects']['input_target']
    if len(offsets)!=2 or any(offset+80>target['class_size'] for offset in offsets):
        raise ValueError('Não foi identificado um par único de mapas no código do término.')
    maps=[{'offset':offset,'entries':read_input_action_map(process.read,target['address']+offset)} for offset in offsets]
    after=observe_action_bindings(process,roots,definitions)
    if after['frame_objects']!=observation['frame_objects'] or after['bindings']!=bindings:
        raise ValueError('Os objetos de entrada mudaram durante a observação.')
    return {'session':process.session,'maps':maps,'macro_state_validated':False,
            'interpretation':'raw_input_entries_only','game_functions_called':False}


def analyze(image, method_rva, process=None, *, follow_macro=False):
    pe = pefile.PE(str(image), fast_load=True)
    try:
        if pe.FILE_HEADER.Machine != 0x8664:
            raise ValueError('A análise exige uma imagem x64.')
        decoder = capstone.Cs(capstone.CS_ARCH_X86, capstone.CS_MODE_64)
        decoder.detail = True
        size = pe.OPTIONAL_HEADER.SizeOfImage

        def instructions(rva, limit):
            if type(rva) is not int or not 0 <= rva < size:
                raise ValueError('RVA fora da imagem.')
            section = pe.get_section_by_rva(rva)
            if section is None or not section.Characteristics & 0x20000000:
                raise ValueError('RVA não pertence a código executável.')
            available = section.VirtualAddress + (section.Misc_VirtualSize if process else section.SizeOfRawData) - rva
            if available <= 0:
                raise ValueError('Não há bytes em disco para este RVA.')
            count = min(limit, available)
            data = process.read(process.base + rva, count) if process else pe.get_data(rva, count)
            return list(decoder.disasm(data, rva))

        primary = instructions(method_rva, 368)
        callees = sorted({ins.operands[0].imm for ins in primary
                          if ins.mnemonic == 'call' and len(ins.operands) == 1
                          and ins.operands[0].type == capstone.CS_OP_IMM})
        secondary=[]
        if follow_macro:
            source=next((ins for ins in primary if ins.address==method_rva+292 and ins.mnemonic=='call'),None)
            stop=next((ins for ins in primary if ins.address==method_rva+270 and ins.mnemonic=='call'),None)
            if source is None or stop is None:raise ValueError('Rota Started/Completed não reconhecida.')
            start=source.operands[0].imm;end=stop.operands[0].imm
            if not 0<end-start<=2048:raise ValueError('Extensão da rota de início não confirmada.')
            secondary=sorted({ins.operands[0].imm for ins in instructions(start,end-start)
                              if ins.mnemonic=='call' and len(ins.operands)==1
                              and ins.operands[0].type==capstone.CS_OP_IMM}-set(callees)-{method_rva})
        lines = []
        for rva, limit in [(method_rva, 368)] + [(rva, 2048) for rva in callees]+[(rva,1024) for rva in secondary]:
            lines.append(f'\nRVA {rva} (0x{rva:x})')
            try:
                decoded=instructions(rva,limit)
            except OSError as exc:
                lines.append(f'UNAVAILABLE: {type(exc).__name__}: {exc}')
                continue
            for ins in decoded:
                lines.append(f'{ins.address:010x}  {ins.mnemonic:8s} {ins.op_str}')
        return '\n'.join(lines) + '\n'
    finally:
        pe.close()


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--image', type=Path, required=True)
    parser.add_argument('--bindings', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--pid', type=int, help='Leitura somente consulta de código carregado; não executa funções.')
    parser.add_argument('--input-maps', action='store_true', help='Observar entradas brutas dos mapas; não infere macro ativo.')
    parser.add_argument('--next-target-bindings', action='store_true', help='Observar os bindings de próximo alvo sem executá-los.')
    parser.add_argument('--session-fields', action='store_true', help='Inventariar os metadados da sessão, sem chamar métodos.')
    parser.add_argument('--macro-subscribers', action='store_true', help='Observar callbacks registrados de Macro, sem executá-los.')
    parser.add_argument('--macro-route',action='store_true',help='Analisar também os callees da rota Started; somente leitura.')
    parser.add_argument('--input-definition',action='store_true',help='Ler a definição nativa de Macro sem executar ações.')
    parser.add_argument('--macro-controls',action='store_true',help='Inspecionar os mapas e um candidato a controle, sem executar métodos.')
    args = parser.parse_args()
    live_observation=args.input_maps or args.next_target_bindings or args.session_fields or args.macro_subscribers or args.input_definition or args.macro_controls
    if (live_observation or args.macro_route) and args.pid is None:
        parser.error('Observações de entrada exigem --pid.')
    if sum((args.input_maps,args.next_target_bindings,args.session_fields,args.macro_subscribers,args.macro_route,args.input_definition,args.macro_controls))>1:
        parser.error('Escolha apenas um tipo de observação.')
    report = json.loads(args.bindings.read_text('utf-8'))
    if 'data' in report:
        if report.get('ok') is not True:
            raise ValueError('A observação fornecida falhou.')
        report = report['data']
    bindings = report['bindings']
    reviewed = {item['method_rva'] for item in bindings if item.get('native_code_validated') is True}
    if len(reviewed) != 1 or len(bindings) != 2:
        raise ValueError('É necessário o par observado de bindings nativos validados.')
    rva = reviewed.pop()
    if args.pid is None:
        result = analyze(args.image, rva)
    else:
        from aion.native_memory import ReadOnlyProcess
        try:
            with ReadOnlyProcess(args.pid, str(args.image), max_bytes=67108864 if live_observation else 131072) as process:
                result = (json.dumps(observe_input_maps(process,next_target_bindings=args.next_target_bindings,session_fields=args.session_fields,subscribers=args.macro_subscribers,input_definition=args.input_definition,controls=args.macro_controls),indent=2) if live_observation else
                          f'Session: {process.session}\n' + analyze(args.image, rva, process,follow_macro=args.macro_route))
        except (OSError,ValueError,RuntimeError) as exc:
            args.output.write_text(json.dumps({'ok':False,'error_type':type(exc).__name__,
                'error':str(exc),'game_functions_called':False},indent=2),encoding='utf-8')
            raise
    args.output.write_text(result, encoding='utf-8')
