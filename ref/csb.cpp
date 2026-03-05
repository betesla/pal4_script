

// 脚本执行控制器主函数 - 管理脚本的完整执行流程，支持两种执行模式：完整执行和步进调试
int __cdecl Script_ExecuteController(void *scriptContext, int executionMode)
{
  Script *scriptObj; // ecx
  double v3; // st7
  Script *scriptContextPtr; // esi
  int result; // eax
  int currentScriptState; // eax
  int savedExecutionLevel; // ebp
  int finalScriptState; // esi

  scriptContextPtr = scriptObj;
  if ( (unsigned int)scriptContext >= 2 )       // executionMode validation: 0=full execution mode, 1=step debug mode
    return -5;
  if ( !scriptObj->scriptData )                 // Check script data pointer at offset +12: NULL check for script content
    return -1;
  currentScriptState = scriptObj->state;        // Get script state from offset +20: 1=INITIALIZED, 2=READY, 3=EXECUTING, 4=COMPLETED, 5=EXCEPTION, 6=PAUSED
  if ( currentScriptState != 2 && currentScriptState != 1 )
    return -1;
  scriptObj->state = 2;                         // Set script state to SCRIPT_READY(2) - mark as ready for execution
  ScriptStack_Push(scriptObj);                  // Push script object to global execution stack for nested call support
  if ( scriptContext )                          // Execution mode branch: 0=full execution, 1=step debug
  {
    savedExecutionLevel = *(_DWORD *)&scriptContextPtr->padding4[29];// Save current execution level (+60) for step debug depth control
    if ( !scriptContextPtr->padding3[2] )       // Step debug mode: check interrupt flag (+26 offset)
    {
      do
      {
        if ( scriptContextPtr->state != 2 )
          break;
        scriptContextPtr->padding3[0] = 1;
        scriptContextPtr->state = 3;
        do
          CSB_VirtualMachine_Execute((CSB_ExecutionContext *)scriptContextPtr, v3, 0);// Step debug engine execution with level control
        while ( scriptContextPtr->state == 3 );
      }
      while ( *(_DWORD *)&scriptContextPtr->padding4[29] > savedExecutionLevel && !scriptContextPtr->padding3[2] );
    }
  }
  else
  {
    scriptContextPtr->padding3[0] = 1;          // Full execution mode: set execution flag (+24) to 1
    scriptContextPtr->state = 3;                // Set script state to SCRIPT_EXECUTING(3)
    do
      CSB_VirtualMachine_Execute((CSB_ExecutionContext *)scriptContextPtr, v3, 0);// Call bytecode interpreter engine - core script execution loop
    while ( scriptContextPtr->state == 3 );
  }
  scriptContextPtr->padding3[0] = 0;            // Cleanup phase: clear execution flag (+24)
  scriptContextPtr->padding3[2] = 0;            // Clear interrupt flag (+26) - reset interrupt state
  ScriptStack_Pop();                            // Pop script object from execution stack - cleanup execution context
  if ( scriptContextPtr->padding3[1] )          // Check exception flag (+25 offset) - detect execution errors
  {
    scriptContextPtr->padding3[1] = 0;          // Clear exception flag and call exception handler
    Script_HandleException(scriptContextPtr);
    scriptContextPtr->state = 5;                // Set script state to SCRIPT_EXCEPTION(5) and return error code 2
    return 2;
  }
  else
  {
    finalScriptState = scriptContextPtr->state; // Check final script state for return value determination
    if ( finalScriptState == 2 )
    {
      return 1;                                 // Return 1: script still in READY state (not fully executed)
    }
    else
    {
      result = 0;                               // Return value logic: 0=success (COMPLETED state), 3=paused (PAUSED state), -1=other states
      if ( finalScriptState != 4 )
      {
        LOBYTE(result) = finalScriptState == 6; // Special case for PAUSED state: return 3 (4*1-1)
        return 4 * result - 1;
      }
    }
  }
  return result;
}

// 脚本执行主函数：检查脚本状态，执行脚本字节码，处理异常和返回结果
int __thiscall Script_Execute(Script *script, double timestamp)
{                                               // 检查脚本数据指针是否有效 (script->script_data != NULL)
  double v2; // st7
  int result; // eax
  int state; // eax
  int v6; // eax

  if ( !script->scriptData )
    return -1;
  state = script->state;                        // 检查脚本状态：必须是INITIALIZED(1)或READY(2)状态
  if ( state != 2 && state != 1 )
    return -1;
  script->state = 2;                            // 设置脚本状态为READY(2)，准备执行
  ScriptStack_Push(script);                     // 将脚本压入执行栈，支持嵌套脚本调用
  while ( !script->padding3[0] )                // 主执行循环：当脚本未执行完成时继续执行
  {
    if ( script->state != 2 )
      break;
    script->state = 3;                          // 设置脚本状态为EXECUTING(3)，开始执行字节码
    do
      CSB_VirtualMachine_Execute((CSB_ExecutionContext *)script, v2, 0);// 调用字节码执行引擎，执行脚本指令
    while ( script->state == 3 );
  }
  script->padding3[0] = 0;                      // 清除执行标志，脚本执行完成
  ScriptStack_Pop();                            // 从执行栈中弹出脚本对象
  if ( script->padding3[1] )                    // 检查是否有异常标志
  {
    script->padding3[1] = 0;                    // 清除异常标志
    Script_HandleException(script);             // 调用异常处理函数
    script->state = 5;                          // 设置脚本状态为EXCEPTION(5)
    return 2;
  }
  else
  {
    v6 = script->state;                         // 根据最终脚本状态返回相应的执行结果
    if ( v6 == 2 )
    {
      return 1;
    }
    else if ( v6 == 4 )
    {
      result = 0;
      script[1].executionLevel = *(_DWORD *)(*(_DWORD *)&script[2].padding1[4] + 20);// PAUSED状态：保存当前执行位置到script+132
    }
    else
    {
      return 4 * (v6 == 6) - 1;
    }
  }
  return result;
}

// CSB_VirtualMachine_Execute: Core CSB virtual machine execution engine. Processes 123 different opcodes including stack operations, control flow, arithmetic, memory access, and native function calls. Central execution loop for all CSB bytecode.
char __userpurge CSB_VirtualMachine_Execute@<al>(
    CSB_ExecutionContext *context@<ecx>,
    double stackValue@<st0>,
    char debugFlag)
{
int returnValue; // eax
CSB_ExecutionContext *scriptContext; // esi
CSB_ExecutionContext *stackBase; // edi
double *stackPointer; // ebp
int *currentInstruction; // ebx
unsigned __int16 v8; // ax
int v9; // edx
CSB_ExecutionContext **v10; // eax
CSB_ExecutionContext **v11; // edx
CSB_ExecutionContext *v12; // eax
void *v13; // edx
CSB_ExecutionContext **v14; // eax
CSB_ExecutionContext **v15; // eax
int v16; // eax
_DWORD *scriptData; // ecx
void *ByteCode; // eax
unsigned __int16 v19; // di
unsigned int v20; // edx
CSB_ExecutionContext **v21; // edx
unsigned int v22; // ecx
CSB_ExecutionContext **v23; // eax
signed int v24; // eax
signed int v25; // eax
unsigned int v26; // eax
signed int v27; // eax
double v28; // st6
double v29; // st6
double v30; // st6
double v31; // st6
double v32; // st6
double v33; // st6
unsigned int v34; // edx
CSB_ExecutionContext **v35; // edx
unsigned int v36; // ecx
CSB_ExecutionContext **v37; // eax
unsigned int v38; // ecx
unsigned int v39; // edx
unsigned int v40; // edx
int v41; // edx
CSB_ExecutionContext *v42; // eax
int v43; // eax
CSB_ExecutionContext **v44; // edx
char v45; // al
__int16 v46; // dx
CSB_ExecutionContext **v47; // edx
const void *v48; // eax
int v49; // eax
int v50; // eax
CSB_ExecutionContext **v51; // edx
CSB_ExecutionContext *v52; // eax
CSB_ExecutionContext **v53; // edx
double v54; // st6
double v55; // st6
double v56; // st6
double v57; // st6
int v58; // ecx
double v59; // st6
CSB_ExecutionContext **v60; // eax
unsigned int v61; // edx
double v62; // st6
double v63; // st6
double v64; // st6
double v65; // st6
CSB_ExecutionContext **v66; // edx
CSB_ExecutionContext **v67; // eax
int *v68; // ebp
CSB_StringEntry *StringTableEntry; // eax
unsigned int v70; // eax
int v71; // eax
int v72; // eax
_DWORD *v73; // edx
int v74; // ebx
_DWORD *DataByEncodedId; // ebp
void *v76; // eax
int v77; // eax
int v78; // eax
double v79; // st6
double v80; // st6
double v81; // st6
double v82; // st6
int v83; // edi
char *ResourceByID; // eax
CSB_ExecutionContext **v85; // edi
CSB_ExecutionContext **v86; // eax
int v87; // edi
int v88; // eax
int v89; // eax
int v90; // eax
void **v91; // eax
int v92; // edi
CSB_ExecutionContext **v93; // ecx
int v94; // edi
unsigned int *v95; // eax
unsigned __int16 v96; // ax
CSB_ExecutionContext **v97; // eax
unsigned int v98; // edx
unsigned int v99; // edx
int v100; // eax
int v101; // ecx
int v103; // [esp-Ch] [ebp-3Ch]
const char *resourceData; // [esp-4h] [ebp-34h]
CSB_ExecutionContext *v105; // [esp+10h] [ebp-20h]
int *v106; // [esp+10h] [ebp-20h]
CSB_ExecutionContext *v107; // [esp+10h] [ebp-20h]
CSB_ExecutionContext **v108; // [esp+14h] [ebp-1Ch]
CSB_ExecutionContext *v109; // [esp+18h] [ebp-18h]
int v110; // [esp+1Ch] [ebp-14h]
int *v111; // [esp+1Ch] [ebp-14h]
__int64 v112; // [esp+28h] [ebp-8h]
CSB_ExecutionContext *debugFlaga; // [esp+34h] [ebp+4h]

LOBYTE(returnValue) = debugFlag;
scriptContext = context;
v109 = context;
if ( !debugFlag )
{
stackBase = (CSB_ExecutionContext *)context->stackBase;// Initialize VM execution state: setup stack base and VM stack pointer
stackPointer = (double *)context->stackPointer;
debugFlaga = stackBase;
v108 = 0;
while ( 1 )
{
  currentInstruction = (int *)scriptContext->currentInstruction;// Bytecode instruction dispatch: 123 instruction opcodes (0x00-0x7A)
  while ( 2 )
  {
    switch ( *(_BYTE *)currentInstruction )
    {
      case 0:
        v8 = *((_WORD *)currentInstruction + 2);// Opcode 0x00: SP_ADD - Increase stack pointer by immediate value (stack allocation)
        currentInstruction = (int *)((char *)currentInstruction + 6);
        stackPointer = (double *)((char *)stackPointer + 4 * v8);
        continue;
      case 1:
        context = (CSB_ExecutionContext *)-*((unsigned __int16 *)currentInstruction + 2);// Opcode 0x01: SP_SUB - Decrease stack pointer by immediate value (stack deallocation)
        currentInstruction = (int *)((char *)currentInstruction + 6);
        stackPointer = (double *)((char *)stackPointer + 4 * (_DWORD)context);
        continue;
      case 2:
        v9 = currentInstruction[1];         // Opcode 0x02: LOAD_CONST - Push immediate constant onto stack
        stackPointer = (double *)((char *)stackPointer - 4);
        currentInstruction += 2;
        *(_DWORD *)stackPointer = v9;
        continue;
      case 3:
        ++currentInstruction;               // Opcode 0x03: LOAD_INDIRECT - Dereference pointer and load value
        context = **(CSB_ExecutionContext ***)stackPointer;
        *(_DWORD *)stackPointer = context;
        continue;
      case 4:
        stackPointer = (double *)((char *)stackPointer - 4);
        v10 = (CSB_ExecutionContext **)((char *)stackBase - 4 * *((__int16 *)currentInstruction + 2));// Opcode 0x04: LOAD_LOCAL - Load local variable value to stack
        currentInstruction = (int *)((char *)currentInstruction + 6);
        context = *v10;
        *(_DWORD *)stackPointer = *v10;
        continue;
      case 5:
        v11 = *(CSB_ExecutionContext ***)stackPointer;// Opcode 0x05: STORE_REF - Store value to reference address and pop
        v12 = (CSB_ExecutionContext *)*((_DWORD *)stackPointer + 1);
        stackPointer = (double *)((char *)stackPointer + 4);
        ++currentInstruction;
        *v11 = v12;
        continue;
      case 6:
        context = *(CSB_ExecutionContext **)stackPointer;// Opcode 0x06: STORE_REF_POP - Store value to reference and pop both operands
        v13 = (void *)*((_DWORD *)stackPointer++ + 1);
        ++currentInstruction;
        context->vtable = v13;
        continue;
      case 7:
        stackPointer = (double *)((char *)stackPointer - 4);
        context = (CSB_ExecutionContext *)((char *)stackBase - 4 * *((__int16 *)currentInstruction + 2));// Opcode 0x07: LOAD_LOCAL_ADDR - Get address of local variable
        currentInstruction = (int *)((char *)currentInstruction + 6);
        *(_DWORD *)stackPointer = context;
        continue;
      case 8:
        context = *(CSB_ExecutionContext **)stackPointer;
        v14 = (CSB_ExecutionContext **)((char *)stackBase - 4 * *((__int16 *)currentInstruction + 2));// Opcode 0x08: STORE_LOCAL - Store value to local variable
        stackPointer = (double *)((char *)stackPointer + 4);
        currentInstruction = (int *)((char *)currentInstruction + 6);
        *v14 = context;
        continue;
      case 9:
        v15 = *(CSB_ExecutionContext ***)stackPointer;// Opcode 0x09: SWAP - Swap top two stack values
        *(_DWORD *)stackPointer = *((_DWORD *)stackPointer + 1);
        *((_DWORD *)stackPointer + 1) = v15;
        ++currentInstruction;
        continue;
      case 0xA:
        ++currentInstruction;
        v108 = *(CSB_ExecutionContext ***)stackPointer;
        continue;
      case 0xB:
        context = (CSB_ExecutionContext *)v108;
        stackPointer = (double *)((char *)stackPointer - 4);
        ++currentInstruction;
        *(_DWORD *)stackPointer = v108;
        continue;
      case 0xC:
        v16 = currentInstruction[1];        // Opcode 0x0C: CALL_SCRIPT - Call subscript function with state preservation
        scriptData = scriptContext->scriptData;
        scriptContext->currentInstruction = currentInstruction + 2;
        scriptContext->stackPointer = stackPointer;
        scriptContext->stackBase = stackBase;
        ByteCode = (void *)Script_GetByteCode(scriptData, v16);
        CSB_PrepareStackFrame(scriptContext, scriptContext->scriptData, ByteCode);
        returnValue = scriptContext->state;
        stackBase = (CSB_ExecutionContext *)scriptContext->stackBase;
        currentInstruction = (int *)scriptContext->currentInstruction;
        stackPointer = (double *)scriptContext->stackPointer;
        debugFlaga = stackBase;
        if ( returnValue == 3 )
          continue;
        return returnValue;
      case 0xD:
        returnValue = *(_DWORD *)&scriptContext->padding3[19];// Opcode 0x0D: INIT_SCRIPT - Initialize new script execution context
        if ( !returnValue )
        {
          scriptContext->state = 4;         // Script completion: Set state to COMPLETED(4) and return success
          return returnValue;
        }
        v19 = *((_WORD *)currentInstruction + 2);
        scriptContext->currentInstruction = currentInstruction;
        scriptContext->stackPointer = stackPointer;
        scriptContext->stackBase = debugFlaga;
        Script_PrepareExecution(scriptContext);
        context = (CSB_ExecutionContext *)scriptContext->stackBase;
        debugFlaga = context;
        stackPointer = (double *)((char *)scriptContext->stackPointer + 4 * v19);
        stackBase = context;
        break;
      case 0xE:
        currentInstruction = (int *)((char *)currentInstruction + currentInstruction[1] + 8);// Opcode 0x0E: SKIP_CODE - Skip over code block (unconditional jump)
        continue;
      case 0xF:
        if ( !*(_DWORD *)stackPointer )     // Opcode 0x0F: JUMP_IF_FALSE - Conditional jump if stack top is false
          currentInstruction = (int *)((char *)currentInstruction + currentInstruction[1]);
        goto LABEL_24;
      case 0x10:
        if ( !*(_DWORD *)stackPointer )
          goto LABEL_24;                    // Opcode 0x10: JUMP_IF_TRUE - Conditional jump if stack top is true
        stackPointer = (double *)((char *)stackPointer + 4);
        currentInstruction = (int *)((char *)currentInstruction + currentInstruction[1] + 8);
        continue;
      case 0x11:
        context = (CSB_ExecutionContext *)(*(_DWORD *)stackPointer == 0);
        *(_DWORD *)stackPointer = context;
        ++currentInstruction;
        continue;
      case 0x12:
        context = *(CSB_ExecutionContext **)stackPointer;
        *(_DWORD *)stackPointer = *(_DWORD *)stackPointer != 0;
        ++currentInstruction;
        continue;
      case 0x13:
        context = *(CSB_ExecutionContext **)stackPointer;
        *(_DWORD *)stackPointer = *(int *)stackPointer < 0;
        ++currentInstruction;
        continue;
      case 0x14:
        context = (CSB_ExecutionContext *)(*(_DWORD *)stackPointer >= 0);
        *(_DWORD *)stackPointer = context;
        ++currentInstruction;
        continue;
      case 0x15:
        context = *(CSB_ExecutionContext **)stackPointer;
        *(_DWORD *)stackPointer = *(_DWORD *)stackPointer > 0;
        ++currentInstruction;
        continue;
      case 0x16:
        context = *(CSB_ExecutionContext **)stackPointer;
        *(_DWORD *)stackPointer = *(_DWORD *)stackPointer <= 0;
        ++currentInstruction;
        continue;
      case 0x17:
        context = *(CSB_ExecutionContext **)stackPointer;// Opcode 0x17: INT_ADD - Integer addition operation
        v20 = *((_DWORD *)stackPointer + 1);
        stackPointer = (double *)((char *)stackPointer + 4);
        ++currentInstruction;
        *(_DWORD *)stackPointer = (char *)context + v20;
        continue;
      case 0x18:
        v21 = *(CSB_ExecutionContext ***)stackPointer;// Opcode 0x18: INT_SUB - Integer subtraction operation
        v22 = *((_DWORD *)stackPointer + 1);
        stackPointer = (double *)((char *)stackPointer + 4);
        context = (CSB_ExecutionContext *)(v22 - (_DWORD)v21);
        ++currentInstruction;
        *(_DWORD *)stackPointer = context;
        continue;
      case 0x19:
        v23 = *(CSB_ExecutionContext ***)stackPointer;// Opcode 0x19: INT_MUL - Integer multiplication operation
        stackPointer = (double *)((char *)stackPointer + 4);
        *(_DWORD *)stackPointer *= (_DWORD)v23;
        ++currentInstruction;
        continue;
      case 0x1A:
        if ( !*(_DWORD *)stackPointer )
          goto LABEL_200;                   // Opcode 0x1A: INT_DIV - Integer division with zero check
        v24 = *((_DWORD *)stackPointer + 1);
        stackPointer = (double *)((char *)stackPointer + 4);
        ++currentInstruction;
        *(_DWORD *)stackPointer = v24 / *((_DWORD *)stackPointer - 1);
        continue;
      case 0x1B:
        if ( !*(_DWORD *)stackPointer )
          goto LABEL_200;                   // Opcode 0x1B: INT_MOD - Integer modulo with zero check
        v25 = *((_DWORD *)stackPointer + 1);
        stackPointer = (double *)((char *)stackPointer + 4);
        ++currentInstruction;
        *(_DWORD *)stackPointer = v25 % *((_DWORD *)stackPointer - 1);
        continue;
      case 0x1C:
        context = (CSB_ExecutionContext *)-*(_DWORD *)stackPointer;
        *(_DWORD *)stackPointer = context;
        ++currentInstruction;
        continue;
      case 0x1D:
        v26 = *((_DWORD *)stackPointer + 1);
        context = *(CSB_ExecutionContext **)stackPointer;
        stackPointer = (double *)((char *)stackPointer + 4);
        v27 = v26 - (_DWORD)context;
        ++currentInstruction;
        if ( v27 )
          *(_DWORD *)stackPointer = 2 * (v27 >= 0) - 1;
        else
          *(_DWORD *)stackPointer = 0;
        continue;
      case 0x1E:
        context = (CSB_ExecutionContext *)(**(_DWORD **)stackPointer + 1);
        ++currentInstruction;
        **(_DWORD **)stackPointer = context;
        continue;
      case 0x1F:
        context = (CSB_ExecutionContext *)(**(_DWORD **)stackPointer - 1);
        ++currentInstruction;
        **(_DWORD **)stackPointer = context;
        continue;
      case 0x20:
        ++currentInstruction;
        *(float *)stackPointer = (float)*(int *)stackPointer;
        continue;
      case 0x21:
        v28 = *(float *)stackPointer + *((float *)stackPointer + 1);
        stackPointer = (double *)((char *)stackPointer + 4);
        ++currentInstruction;
        *(float *)stackPointer = v28;
        continue;
      case 0x22:
        v29 = *((float *)stackPointer + 1) - *(float *)stackPointer;
        stackPointer = (double *)((char *)stackPointer + 4);
        ++currentInstruction;
        *(float *)stackPointer = v29;
        continue;
      case 0x23:
        v30 = *(float *)stackPointer * *((float *)stackPointer + 1);
        stackPointer = (double *)((char *)stackPointer + 4);
        ++currentInstruction;
        *(float *)stackPointer = v30;
        continue;
      case 0x24:
        if ( !*(_DWORD *)stackPointer )
          goto LABEL_200;                   // Opcode 0x24: FLOAT_DIV - Single-precision floating point division with zero check
        v31 = *((float *)stackPointer + 1) / *(float *)stackPointer;
        stackPointer = (double *)((char *)stackPointer + 4);
        ++currentInstruction;
        *(float *)stackPointer = v31;
        continue;
      case 0x25:
        if ( !*(_DWORD *)stackPointer )
          goto LABEL_200;
        v32 = *((float *)stackPointer + 1);
        stackPointer = (double *)((char *)stackPointer + 4);
        Math_CIasin_Internal((int)context);
        *(float *)stackPointer = v32;
        ++currentInstruction;
        continue;
      case 0x26:
        *(float *)stackPointer = -*(float *)stackPointer;
        ++currentInstruction;
        continue;
      case 0x27:
        v33 = *((float *)stackPointer + 1) - *(float *)stackPointer;
        stackPointer = (double *)((char *)stackPointer + 4);
        if ( v33 == 0.0 )
        {
          ++currentInstruction;
          *(_DWORD *)stackPointer = 0;
          continue;
        }
        if ( v33 >= 0.0 )
          goto LABEL_59;
        ++currentInstruction;
        *(_DWORD *)stackPointer = -1;
        continue;
      case 0x28:
        ++currentInstruction;
        **(float **)stackPointer = **(float **)stackPointer + 1.0;
        continue;
      case 0x29:
        ++currentInstruction;
        **(float **)stackPointer = **(float **)stackPointer - 1.0;
        continue;
      case 0x2A:
      case 0x33:
        *(_DWORD *)stackPointer = CRT_Ftol(stackValue);
        goto LABEL_63;
      case 0x2B:
        ++currentInstruction;
        *(_DWORD *)stackPointer = ~*(_DWORD *)stackPointer;
        continue;
      case 0x2C:
        context = *(CSB_ExecutionContext **)stackPointer;
        v34 = *((_DWORD *)stackPointer + 1);
        stackPointer = (double *)((char *)stackPointer + 4);
        ++currentInstruction;
        *(_DWORD *)stackPointer = (unsigned int)context & v34;
        continue;
      case 0x2D:
        v35 = *(CSB_ExecutionContext ***)stackPointer;
        v36 = *((_DWORD *)stackPointer + 1);
        stackPointer = (double *)((char *)stackPointer + 4);
        context = (CSB_ExecutionContext *)((unsigned int)v35 | v36);
        ++currentInstruction;
        *(_DWORD *)stackPointer = context;
        continue;
      case 0x2E:
        v37 = *(CSB_ExecutionContext ***)stackPointer;
        v38 = *((_DWORD *)stackPointer + 1);
        stackPointer = (double *)((char *)stackPointer + 4);
        context = (CSB_ExecutionContext *)((unsigned int)v37 ^ v38);
        ++currentInstruction;
        *(_DWORD *)stackPointer = context;
        continue;
      case 0x2F:
        context = *(CSB_ExecutionContext **)stackPointer;
        v39 = *((_DWORD *)stackPointer + 1);
        stackPointer = (double *)((char *)stackPointer + 4);
        ++currentInstruction;
        *(_DWORD *)stackPointer = v39 << (char)context;
        continue;
      case 0x30:
        context = *(CSB_ExecutionContext **)stackPointer;
        v40 = *((_DWORD *)stackPointer + 1);
        stackPointer = (double *)((char *)stackPointer + 4);
        ++currentInstruction;
        *(_DWORD *)stackPointer = v40 >> (char)context;
        continue;
      case 0x31:
        v41 = *((_DWORD *)stackPointer + 1);
        context = *(CSB_ExecutionContext **)stackPointer;
        stackPointer = (double *)((char *)stackPointer + 4);
        ++currentInstruction;
        *(_DWORD *)stackPointer = v41 >> (char)context;
        continue;
      case 0x32:
        ++currentInstruction;
        *(float *)stackPointer = (float)*(unsigned int *)stackPointer;
        continue;
      case 0x34:
        v42 = (CSB_ExecutionContext *)*((_DWORD *)stackPointer + 1);
        context = *(CSB_ExecutionContext **)stackPointer;
        stackPointer = (double *)((char *)stackPointer + 4);
        if ( v42 == context )
        {
          ++currentInstruction;
          *(_DWORD *)stackPointer = 0;
        }
        else
        {
          v43 = -(v42 < context);
          LOBYTE(v43) = v43 & 0xFE;
          ++currentInstruction;
          *(_DWORD *)stackPointer = v43 + 1;
        }
        continue;
      case 0x35:
        context = (CSB_ExecutionContext *)*(char *)stackPointer;
        *(_DWORD *)stackPointer = context;
        ++currentInstruction;
        continue;
      case 0x36:
        *(_DWORD *)stackPointer = *(__int16 *)stackPointer;
        ++currentInstruction;
        continue;
      case 0x37:
        ++currentInstruction;
        *(_DWORD *)stackPointer = *(unsigned __int8 *)stackPointer;
        continue;
      case 0x38:
        ++currentInstruction;
        context = (CSB_ExecutionContext *)*(unsigned __int16 *)stackPointer;
        *(_DWORD *)stackPointer = context;
        continue;
      case 0x39:
        v44 = *(CSB_ExecutionContext ***)stackPointer;
        v45 = *((_BYTE *)stackPointer + 4);
        stackPointer = (double *)((char *)stackPointer + 4);
        ++currentInstruction;
        *(_BYTE *)v44 = v45;
        continue;
      case 0x3A:
        context = *(CSB_ExecutionContext **)stackPointer;
        v46 = *((_WORD *)stackPointer + 2);
        stackPointer = (double *)((char *)stackPointer + 4);
        ++currentInstruction;
        LOWORD(context->vtable) = v46;
        continue;
      case 0x3B:
        ++**(_WORD **)stackPointer;
        ++currentInstruction;
        continue;
      case 0x3C:
        LOBYTE(context) = **(_BYTE **)stackPointer + 1;
        ++currentInstruction;
        **(_BYTE **)stackPointer = (_BYTE)context;
        continue;
      case 0x3D:
        --**(_WORD **)stackPointer;
        ++currentInstruction;
        continue;
      case 0x3E:
        LOBYTE(context) = **(_BYTE **)stackPointer - 1;
        ++currentInstruction;
        **(_BYTE **)stackPointer = (_BYTE)context;
        continue;
      case 0x3F:
        stackPointer = (double *)((char *)stackPointer - 4);
        ++currentInstruction;
        *(_DWORD *)stackPointer = 0;
        continue;
      case 0x40:
        v47 = *(CSB_ExecutionContext ***)stackPointer;
        v48 = (const void *)*((_DWORD *)stackPointer + 1);
        stackPointer = (double *)((char *)stackPointer + 4);
        if ( !v48 || !v47 )
          goto LABEL_187;
        qmemcpy(v47, v48, 4 * *((unsigned __int16 *)currentInstruction + 2));
        currentInstruction = (int *)((char *)currentInstruction + 6);
        context = 0;
        scriptContext = v109;
        stackBase = debugFlaga;
        continue;
      case 0x41:
        v49 = currentInstruction[1];
        stackPointer = (double *)((char *)stackPointer - 4);
        currentInstruction += 2;
        if ( v49 >= 0 )
        {
          context = (CSB_ExecutionContext *)*((_DWORD *)scriptContext->scriptData + 88);
          *(_DWORD *)stackPointer = (char *)context + 4 * (unsigned __int16)v49;
        }
        else
        {
          context = *(CSB_ExecutionContext **)(*(_DWORD *)(*(_DWORD *)&scriptContext->padding1[8] + 228)
                                             - (4 * v49
                                              + 4));
          *(_DWORD *)stackPointer = context;
        }
        continue;
      case 0x42:
        v50 = currentInstruction[1];
        --stackPointer;
        currentInstruction += 3;
        *(_DWORD *)stackPointer = v50;
        context = (CSB_ExecutionContext *)*(currentInstruction - 1);
        *((_DWORD *)stackPointer + 1) = context;
        continue;
      case 0x43:
        v51 = *(CSB_ExecutionContext ***)stackPointer;
        v52 = (CSB_ExecutionContext *)*((_DWORD *)stackPointer + 1);
        stackPointer = (double *)((char *)stackPointer + 4);
        ++currentInstruction;
        *v51 = v52;
        context = (CSB_ExecutionContext *)*((_DWORD *)stackPointer + 1);
        v51[1] = context;
        continue;
      case 0x44:
        v53 = *(CSB_ExecutionContext ***)stackPointer;
        stackPointer = (double *)((char *)stackPointer - 4);
        ++currentInstruction;
        *(_DWORD *)stackPointer = *v53;
        context = v53[1];
        *((_DWORD *)stackPointer + 1) = context;
        continue;
      case 0x45:
        *stackPointer = -*stackPointer;
        ++currentInstruction;
        continue;
      case 0x46:
        ++currentInstruction;
        *(double *)*(_DWORD *)stackPointer = *(double *)*(_DWORD *)stackPointer + 1.0;
        continue;
      case 0x47:
        ++currentInstruction;
        *(double *)*(_DWORD *)stackPointer = *(double *)*(_DWORD *)stackPointer - 1.0;
        continue;
      case 0x48:
        v54 = *stackPointer + stackPointer[1];
        ++stackPointer;
        ++currentInstruction;
        *stackPointer = v54;
        continue;
      case 0x49:
        v55 = stackPointer[1] - *stackPointer;
        ++stackPointer;
        ++currentInstruction;
        *stackPointer = v55;
        continue;
      case 0x4A:
        v56 = *stackPointer * stackPointer[1];
        ++stackPointer;
        ++currentInstruction;
        *stackPointer = v56;
        continue;
      case 0x4B:
        if ( !*(_QWORD *)stackPointer )
          goto LABEL_200;
        v57 = stackPointer[1] / *stackPointer;
        ++stackPointer;
        ++currentInstruction;
        *stackPointer = v57;
        continue;
      case 0x4C:
        v58 = *((_DWORD *)stackPointer + 1);
        if ( !*(_QWORD *)stackPointer )
        {
LABEL_200:
          resourceData = aDivideByZero;     // Error handler: Division by zero exception - set error state and return
          goto LABEL_188;
        }
        v59 = stackPointer[1];
        ++stackPointer;
        Math_CIasin_Internal(v58);
        *stackPointer = v59;
        ++currentInstruction;
        continue;
      case 0x4D:
        v60 = *(CSB_ExecutionContext ***)stackPointer;
        context = (CSB_ExecutionContext *)*((_DWORD *)stackPointer + 1);
        *(_DWORD *)stackPointer = *((_DWORD *)stackPointer + 2);
        v61 = *((_DWORD *)stackPointer + 3);
        *((_DWORD *)stackPointer + 2) = v60;
        *((_DWORD *)stackPointer + 1) = v61;
        *((_DWORD *)stackPointer + 3) = context;
        ++currentInstruction;
        continue;
      case 0x4E:
        v62 = stackPointer[1] - *stackPointer;
        stackPointer = (double *)((char *)stackPointer + 12);
        if ( v62 == 0.0 )
        {
          ++currentInstruction;
          *(_DWORD *)stackPointer = 0;
        }
        else if ( v62 >= 0.0 )
        {
LABEL_59:
          ++currentInstruction;
          *(_DWORD *)stackPointer = 1;
        }
        else
        {
          ++currentInstruction;
          *(_DWORD *)stackPointer = -1;
        }
        continue;
      case 0x4F:
      case 0x50:
        stackPointer = (double *)((char *)stackPointer + 4);
        ++currentInstruction;
        *(_DWORD *)stackPointer = CRT_Ftol(stackValue);
        continue;
      case 0x51:
        v63 = *stackPointer;
        stackPointer = (double *)((char *)stackPointer + 4);
        ++currentInstruction;
        *(float *)stackPointer = v63;
        continue;
      case 0x52:
        v64 = (double)*(int *)stackPointer;
        stackPointer = (double *)((char *)stackPointer - 4);
        ++currentInstruction;
        *stackPointer = v64;
        continue;
      case 0x53:
        v112 = *(unsigned int *)stackPointer;
        stackPointer = (double *)((char *)stackPointer - 4);
        ++currentInstruction;
        *stackPointer = (double)v112;
        continue;
      case 0x54:
        v65 = *(float *)stackPointer;
        stackPointer = (double *)((char *)stackPointer - 4);
        ++currentInstruction;
        *stackPointer = v65;
        continue;
      case 0x55:
        context = *(CSB_ExecutionContext **)stackPointer;
        stackPointer = (double *)((char *)stackPointer + 4);
        currentInstruction += 2 * (_DWORD)context + 1;
        continue;
      case 0x56:
        v66 = *(CSB_ExecutionContext ***)stackPointer;
        stackPointer = (double *)((char *)stackPointer + 4);
        *(_DWORD *)&scriptContext->padding3[7] = v66;
        ++currentInstruction;
        continue;
      case 0x57:
        v67 = *(CSB_ExecutionContext ***)stackPointer++;
        *(_DWORD *)&scriptContext->padding3[7] = v67;
        context = (CSB_ExecutionContext *)*((_DWORD *)stackPointer - 1);
        *(_DWORD *)&scriptContext->padding3[11] = context;
        ++currentInstruction;
        continue;
      case 0x58:
        stackPointer = (double *)((char *)stackPointer - 4);
        ++currentInstruction;
        *(_DWORD *)stackPointer = *(_DWORD *)&scriptContext->padding3[7];
        continue;
      case 0x59:
        --stackPointer;
        ++currentInstruction;
        *(_DWORD *)stackPointer = *(_DWORD *)&scriptContext->padding3[7];
        context = *(CSB_ExecutionContext **)&scriptContext->padding3[11];
        *((_DWORD *)stackPointer + 1) = context;
        continue;
      case 0x5A:
        v68 = (int *)stackPointer - 1;
        StringTableEntry = CSB_GetStringTableEntry(
                             (CSB_ExecutionContext *)scriptContext->scriptData,
                             *((unsigned __int16 *)currentInstruction + 2));
        *v68 = StringTableEntry->string_id;
        stackPointer = (double *)(v68 - 1);
        *(_DWORD *)stackPointer = String_GetContentFromEntry(StringTableEntry->string_id);
        currentInstruction = (int *)((char *)currentInstruction + 6);
        continue;
      case 0x5B:
        if ( *(int *)stackPointer >= 0 )
          goto LABEL_24;
        stackPointer = (double *)((char *)stackPointer + 4);
        currentInstruction = (int *)((char *)currentInstruction + currentInstruction[1] + 8);
        continue;
      case 0x5C:
        if ( *(int *)stackPointer < 0 )
          goto LABEL_24;
        stackPointer = (double *)((char *)stackPointer + 4);
        currentInstruction = (int *)((char *)currentInstruction + currentInstruction[1] + 8);
        continue;
      case 0x5D:
        if ( *(int *)stackPointer <= 0 )
          goto LABEL_24;
        stackPointer = (double *)((char *)stackPointer + 4);
        currentInstruction = (int *)((char *)currentInstruction + currentInstruction[1] + 8);
        continue;
      case 0x5E:
        if ( *(int *)stackPointer > 0 )
        {
LABEL_24:
          stackPointer = (double *)((char *)stackPointer + 4);
          currentInstruction += 2;
        }
        else
        {
          stackPointer = (double *)((char *)stackPointer + 4);
          currentInstruction = (int *)((char *)currentInstruction + currentInstruction[1] + 8);
        }
        continue;
      case 0x5F:
        context = (CSB_ExecutionContext *)currentInstruction[1];
        currentInstruction += 2;
        if ( *(CSB_ExecutionContext **)stackPointer == context )
        {
          *(_DWORD *)stackPointer = 0;
        }
        else
        {
          context = (CSB_ExecutionContext *)(2 * (*(_DWORD *)stackPointer - (int)context >= 0) - 1);
          *(_DWORD *)stackPointer = context;
        }
        continue;
      case 0x60:
        v70 = currentInstruction[1];
        context = *(CSB_ExecutionContext **)stackPointer;
        if ( *(_DWORD *)stackPointer == v70 )
        {
          currentInstruction += 2;
          *(_DWORD *)stackPointer = 0;
        }
        else
        {
          v71 = -(*(_DWORD *)stackPointer < v70);
          LOBYTE(v71) = v71 & 0xFE;
          currentInstruction += 2;
          *(_DWORD *)stackPointer = v71 + 1;
        }
        continue;
      case 0x61:
        v103 = currentInstruction[1];       // Opcode 0x61: CALL_NATIVE - Call native game function with argument passing
        scriptContext->currentInstruction = currentInstruction;
        scriptContext->stackPointer = stackPointer;
        scriptContext->stackBase = stackBase;
        stackPointer = (double *)((char *)stackPointer + 4 * Script_ExecuteFunction(v103, (int)scriptContext, 0));
        LOBYTE(returnValue) = scriptContext->errorFlag;
        currentInstruction += 2;
        if ( (_BYTE)returnValue )
          goto LABEL_161;
        if ( scriptContext->state == 3 )
          continue;
        scriptContext->stackBase = stackBase;
        scriptContext->currentInstruction = currentInstruction;
        scriptContext->stackPointer = stackPointer;
        return returnValue;
      case 0x62:
        v72 = currentInstruction[1];        // Opcode 0x62: CALL_EXTERNAL - Call external library function
        v73 = scriptContext->scriptData;
        scriptContext->stackPointer = stackPointer;
        scriptContext->currentInstruction = currentInstruction + 2;
        scriptContext->stackBase = stackBase;
        v74 = *(_DWORD *)(v73[82] + 8 * (unsigned __int16)v72 + 4);
        if ( v74 == -1 )
        {
          LOBYTE(returnValue) = CSB_HandleRuntimeError(scriptContext, aUnboundFunctio);// Error handler: Unbound function call exception - missing function binding
          return returnValue;
        }
        DataByEncodedId = (_DWORD *)scriptGetDataByEncodedId(*(_DWORD **)&scriptContext->padding1[8], v74);
        v76 = (void *)Script_GetByteCode(DataByEncodedId, v74);
        CSB_PrepareStackFrame(scriptContext, DataByEncodedId, v76);
        returnValue = scriptContext->state;
        stackBase = (CSB_ExecutionContext *)scriptContext->stackBase;
        currentInstruction = (int *)scriptContext->currentInstruction;
        stackPointer = (double *)scriptContext->stackPointer;
        debugFlaga = stackBase;
        if ( returnValue != 3 )
          return returnValue;
        continue;
      case 0x63:
        v77 = currentInstruction[1];
        stackPointer = (double *)((char *)stackPointer - 4);
        if ( v77 >= 0 )
        {
          currentInstruction += 2;
          context = (CSB_ExecutionContext *)*((_DWORD *)scriptContext->scriptData + 88);
          *(_DWORD *)stackPointer = *((_DWORD *)&context->vtable + (unsigned __int16)v77);
        }
        else
        {
          context = (CSB_ExecutionContext *)(*(_DWORD *)(*(_DWORD *)&scriptContext->padding1[8] + 228)
                                           - (4 * v77
                                            + 4));
          currentInstruction += 2;
          *(_DWORD *)stackPointer = *(_DWORD *)context->vtable;
        }
        continue;
      case 0x64:
        v78 = currentInstruction[1];
        stackPointer = (double *)((char *)stackPointer + 4);
        if ( v78 >= 0 )
        {
          currentInstruction += 2;
          context = (CSB_ExecutionContext *)*((_DWORD *)stackPointer - 1);
          *(_DWORD *)(*((_DWORD *)scriptContext->scriptData + 88) + 4 * (unsigned __int16)v78) = context;
        }
        else
        {
          context = (CSB_ExecutionContext *)*((_DWORD *)stackPointer - 1);
          currentInstruction += 2;
          **(_DWORD **)(*(_DWORD *)(*(_DWORD *)&scriptContext->padding1[8] + 228) - (4 * v78 + 4)) = context;
        }
        continue;
      case 0x65:
        context = (CSB_ExecutionContext *)(currentInstruction[1] + *(_DWORD *)stackPointer);
        currentInstruction += 2;
        *(_DWORD *)stackPointer = context;
        continue;
      case 0x66:
        context = (CSB_ExecutionContext *)(*(_DWORD *)stackPointer - currentInstruction[1]);
        currentInstruction += 2;
        *(_DWORD *)stackPointer = context;
        continue;
      case 0x67:
        v79 = *(float *)stackPointer - *((float *)currentInstruction + 1);
        if ( v79 == 0.0 )
        {
          currentInstruction += 2;
          *(_DWORD *)stackPointer = 0;
        }
        else
        {
          currentInstruction += 2;
          if ( v79 >= 0.0 )
            *(_DWORD *)stackPointer = 1;
          else
            *(_DWORD *)stackPointer = -1;
        }
        continue;
      case 0x68:
        v80 = *((float *)currentInstruction + 1) + *(float *)stackPointer;
        currentInstruction += 2;
        *(float *)stackPointer = v80;
        continue;
      case 0x69:
        v81 = *(float *)stackPointer - *((float *)currentInstruction + 1);
        currentInstruction += 2;
        *(float *)stackPointer = v81;
        continue;
      case 0x6A:
        context = (CSB_ExecutionContext *)(*(_DWORD *)stackPointer * currentInstruction[1]);
        *(_DWORD *)stackPointer = context;
        currentInstruction += 2;
        continue;
      case 0x6B:
        v82 = *((float *)currentInstruction + 1) * *(float *)stackPointer;
        currentInstruction += 2;
        *(float *)stackPointer = v82;
        continue;
      case 0x6C:
        if ( LOBYTE(scriptContext[1].stackBase) )// Opcode 0x6C: DEBUGGER_CHECK - Check for script pause/breakpoint condition
        {
          scriptContext->currentInstruction = currentInstruction;
          scriptContext->stackPointer = stackPointer;
          scriptContext->stackBase = stackBase;
          CSB_ScriptEngine_ExecuteCall(scriptContext);
        }
        LOBYTE(returnValue) = scriptContext->errorFlag;
        ++currentInstruction;
        if ( !(_BYTE)returnValue )
          continue;
LABEL_161:
        scriptContext->stackBase = stackBase;
        scriptContext->currentInstruction = currentInstruction;
        scriptContext->stackPointer = stackPointer;
        scriptContext->state = 2;
        return returnValue;
      case 0x6D:
        v83 = currentInstruction[2];
        v110 = currentInstruction[1];       // Opcode 0x6D: LOAD_RESOURCE - Load script resource with callback execution
        ResourceByID = (char *)Script_LoadResourceByID((_DWORD *)scriptContext->scriptData, v110);
        v105 = (CSB_ExecutionContext *)ResourceByID;
        if ( v83 )
        {
          scriptContext->currentInstruction = currentInstruction;
          scriptContext->stackPointer = stackPointer;
          scriptContext->stackBase = debugFlaga;
          stackPointer = (double *)((char *)stackPointer
                                  + 4 * Script_ExecuteFunction(v83, (int)scriptContext, ResourceByID));
        }
        v85 = *(CSB_ExecutionContext ***)stackPointer;
        stackPointer = (double *)((char *)stackPointer + 4);
        if ( v85 )
        {
          context = v105;
          *v85 = v105;
        }
        LOBYTE(returnValue) = scriptContext->errorFlag;
        currentInstruction += 3;
        if ( (_BYTE)returnValue )
        {
          scriptContext->currentInstruction = currentInstruction;
          scriptContext->stackPointer = stackPointer;
          scriptContext->stackBase = debugFlaga;
          scriptContext->state = 2;
          return returnValue;
        }
        if ( scriptContext->state != 3 )
        {
          v101 = (int)scriptContext->scriptData;
          scriptContext->currentInstruction = currentInstruction;
          scriptContext->stackPointer = stackPointer;
          scriptContext->stackBase = debugFlaga;
          LOBYTE(returnValue) = CSB_ScriptData_CallResourceDestructor(v101, v110, v105);
          *v85 = 0;
          return returnValue;
        }
        stackBase = debugFlaga;
        continue;
      case 0x6E:
        v86 = *(CSB_ExecutionContext ***)stackPointer;// Opcode 0x6E: FREE_RESOURCE - Release script resource and cleanup memory
        stackPointer = (double *)((char *)stackPointer + 4);
        v106 = (int *)v86;
        if ( v86 && *v86 )
        {
          v87 = currentInstruction[1];
          v88 = *(_DWORD *)(*((_DWORD *)scriptContext->scriptData + 100) + 4 * v87);
          scriptContext->currentInstruction = currentInstruction;
          v89 = v88 + 56;
          scriptContext->stackPointer = stackPointer;
          scriptContext->stackBase = debugFlaga;
          if ( *(_DWORD *)(v89 + 16) )
          {
            CSB_ReleaseResource(*(_DWORD **)&scriptContext->padding1[8], *v106, *(_DWORD *)(v89 + 16));
          }
          else
          {
            v90 = *(_DWORD *)(v89 + 4);
            if ( v90 )
              CSB_ReleaseResource(*(_DWORD **)&scriptContext->padding1[8], *v106, v90);
            CSB_ScriptData_CallResourceDestructor((int)scriptContext->scriptData, v87, (void *)*v106);
          }
          stackBase = debugFlaga;
          *v106 = 0;
        }
        currentInstruction += 2;
        continue;
      case 0x6F:
        context = (CSB_ExecutionContext *)(4 * *((__int16 *)currentInstruction + 2));
        *(_DWORD *)&scriptContext[1].errorFlag = 0;
        currentInstruction = (int *)((char *)currentInstruction + 6);
        scriptContext[1].state = *(_DWORD *)((char *)stackBase - (char *)context);
        *(_DWORD *)((char *)stackBase - (char *)context) = 0;
        continue;
      case 0x70:
        context = (CSB_ExecutionContext *)((char *)stackBase - 4 * *((__int16 *)currentInstruction + 2));
        currentInstruction = (int *)((char *)currentInstruction + 6);
        context->vtable = (void *)scriptContext[1].state;
        scriptContext[1].state = 0;
        continue;
      case 0x71:
        context = (CSB_ExecutionContext *)((char *)stackPointer + 4 * *((unsigned __int16 *)currentInstruction + 2));
        v91 = &stackBase->vtable - (int)context->vtable;
        currentInstruction = (int *)((char *)currentInstruction + 6);
        context->vtable = *v91;
        *v91 = 0;
        continue;
      case 0x72:
        stackPointer = (double *)((char *)stackPointer + 4);
        v111 = (int *)*((_DWORD *)stackPointer - 1);
        v92 = *(_DWORD *)(*((_DWORD *)scriptContext->scriptData + 100) + 4 * currentInstruction[1]);
        v93 = *(CSB_ExecutionContext ***)stackPointer;
        scriptContext->currentInstruction = currentInstruction;
        scriptContext->stackPointer = stackPointer;
        scriptContext->stackBase = debugFlaga;
        v94 = v92 + 56;
        v107 = (CSB_ExecutionContext *)v93;
        if ( *v111 )
          CSB_ReleaseResource(*(_DWORD **)&scriptContext->padding1[8], *v111, *(_DWORD *)(v94 + 16));
        if ( v107 )
          CSB_ReleaseResource(*(_DWORD **)&scriptContext->padding1[8], (int)v107, *(_DWORD *)(v94 + 12));
        context = v107;
        stackBase = debugFlaga;
        currentInstruction += 2;
        *v111 = (int)v107;
        continue;
      case 0x73:
        if ( !*(_DWORD *)stackPointer )
        {
LABEL_187:
          resourceData = aNullPointerAcc;   // Error handler: Null pointer access exception - runtime safety check
LABEL_188:
          scriptContext->stackBase = stackBase;
          scriptContext->stackPointer = stackPointer;
          scriptContext->currentInstruction = currentInstruction;
          LOBYTE(returnValue) = CSB_HandleRuntimeError(scriptContext, resourceData);
          return returnValue;
        }
LABEL_63:
        ++currentInstruction;
        continue;
      case 0x74:
        ++currentInstruction;
        context = (CSB_ExecutionContext *)**(unsigned __int8 **)stackPointer;
        *(_DWORD *)stackPointer = context;
        continue;
      case 0x75:
        ++currentInstruction;
        *(_DWORD *)stackPointer = **(unsigned __int16 **)stackPointer;
        continue;
      case 0x76:
        v95 = (unsigned int *)stackPointer + *((unsigned __int16 *)currentInstruction + 2);
        context = (CSB_ExecutionContext *)((char *)stackBase - 4 * *v95);
        currentInstruction = (int *)((char *)currentInstruction + 6);
        *v95 = (unsigned int)context->vtable;
        continue;
      case 0x77:
        v96 = *((_WORD *)currentInstruction + 2);
        context = (CSB_ExecutionContext *)(4 * *((_DWORD *)stackPointer + v96));
        currentInstruction = (int *)((char *)currentInstruction + 6);
        *((_DWORD *)stackPointer + v96) = (char *)stackBase - (char *)context;
        continue;
      case 0x78:
        v97 = *(CSB_ExecutionContext ***)stackPointer;
        context = (CSB_ExecutionContext *)*((_DWORD *)stackPointer + 1);
        v98 = *((_DWORD *)stackPointer + 2);
        *(_DWORD *)stackPointer = context;
        *((_DWORD *)stackPointer + 1) = v98;
        *((_DWORD *)stackPointer + 2) = v97;
        ++currentInstruction;
        continue;
      case 0x79:
        context = (CSB_ExecutionContext *)*((_DWORD *)stackPointer + 1);
        v99 = *((_DWORD *)stackPointer + 2);
        *((_DWORD *)stackPointer + 1) = *(_DWORD *)stackPointer;
        *(_DWORD *)stackPointer = v99;
        *((_DWORD *)stackPointer + 2) = context;
        ++currentInstruction;
        continue;
      case 0x7A:
        v100 = currentInstruction[1];
        stackPointer = (double *)((char *)stackPointer - 4);
        if ( v100 == -1 )
        {
          *(_DWORD *)stackPointer = -1;
          currentInstruction += 2;
        }
        else
        {
          currentInstruction += 2;
          context = *(CSB_ExecutionContext **)(*(_DWORD *)(*((_DWORD *)scriptContext->scriptData + 100) + 4 * v100)
                                             + 48);
          *(_DWORD *)stackPointer = context;
        }
        continue;
      default:
        continue;                           // Jump table dispatch for optimal instruction execution
    }
    break;
  }
}
}
return returnValue;
}
int __cdecl Script_ExecuteFunction(int a1, int a2, char *a3)
{
  _DWORD *v3; // esi
  int v4; // edx
  int v5; // ebx
  int v6; // ebx
  int v7; // ebp
  const void **v8; // esi
  __int64 *Resource; // eax
  int v10; // ecx
  __int64 *v11; // edi
  char *v12; // eax
  char *v13; // eax
  bool v14; // zf
  int v16; // edi
  int v17; // ecx
  int StackSize; // eax
  _DWORD *v19; // esi
  bool v20; // cc
  int v21; // edx
  __int64 v22; // rax
  __int64 **v23; // esi
  int v24; // edx
  int v25; // ecx
  int v26; // edx
  int v27; // ebx
  int v28; // edi
  int v29; // eax
  int v30; // esi
  int v31; // eax
  int v32; // eax
  __int64 v33; // [esp+10h] [ebp-134h]
  int (__cdecl *v34)(int, int); // [esp+18h] [ebp-12Ch]
  int v35; // [esp+1Ch] [ebp-128h]
  int v36; // [esp+20h] [ebp-124h]
  const void **v37; // [esp+24h] [ebp-120h]
  __int64 *v38; // [esp+28h] [ebp-11Ch]
  int v39; // [esp+28h] [ebp-11Ch]
  int v40; // [esp+2Ch] [ebp-118h]
  int v41; // [esp+30h] [ebp-114h]
  int v42; // [esp+30h] [ebp-114h]
  _DWORD *v43; // [esp+34h] [ebp-110h]
  int v44; // [esp+38h] [ebp-10Ch]
  char *v45; // [esp+3Ch] [ebp-108h]
  _DWORD v46[2]; // [esp+40h] [ebp-104h] BYREF
  char v47; // [esp+48h] [ebp-FCh] BYREF

  v3 = *(_DWORD **)(a2 + 12);
  v43 = v3;
  v4 = *(_DWORD *)(v3[69] + 4 * (-1 - a1));
  v35 = v4;
  v5 = *(_DWORD *)(v4 + 8);
  v40 = v5;
  if ( !v5 || v5 == 14 )
    return CSB_ScriptEngine_InvokeMethod(a2, a1, (int)a3);
  v6 = *(_DWORD *)(v4 + 24);
  v33 = 0LL;
  v7 = *(_DWORD *)(v3[66] + 4 * (-1 - a1));
  v8 = *(const void ***)(a2 + 80);
  v34 = *(int (__cdecl **)(int, int))v4;
  v38 = 0;
  *(_DWORD *)(a2 + 132) = *(_DWORD *)(v7 + 20);
  v45 = 0;
  v46[0] = v6;
  if ( !(unsigned __int8)CSB_Script_IsObjectValid(v7 + 12) || *(_BYTE *)(v7 + 28) || *(_BYTE *)(v7 + 30) )
  {
    v11 = 0;
    v10 = v35;
  }
  else
  {
    Resource = (__int64 *)CSB_AllocateResource(v43, *(_DWORD *)(*(_DWORD *)(v7 + 20) + 48));
    v10 = v35;
    v11 = Resource;
    v38 = Resource;
    if ( *(_BYTE *)(v35 + 16) )
      ++v40;
  }
  if ( v40 >= 6 )
  {
    v12 = a3;
    if ( a3 )
    {
      v45 = a3;
      goto LABEL_16;
    }
    v13 = (char *)*v8;
    v14 = *v8 == 0;
    v46[0] = v6 + 1;
    if ( v14 )
    {
      CSB_HandleRuntimeError((CSB_ExecutionContext *)a2, aNullPointerAcc);
      CSB_CallResourceDestructor(v43, *(_DWORD *)(*(_DWORD *)(v7 + 20) + 48), v11);
      return 0;
    }
    ++v8;
    v45 = &v13[*(_DWORD *)(v10 + 4)];
  }
  v12 = v45;
LABEL_16:
  if ( *(_BYTE *)(v10 + 28) )
  {
    v6 = 0;
    v16 = 1;
    v44 = 1;
    v41 = 0;
    if ( *(int *)(v7 + 36) > 0 )
    {
      v36 = 0;
      v37 = v8;
      do
      {
        if ( !(unsigned __int8)CSB_Script_IsObjectValid(v36 + *(_DWORD *)(v7 + 32))
          || (v17 = v36 + *(_DWORD *)(v7 + 32), *(_BYTE *)(v17 + 18))
          || *(_BYTE *)(v17 + 16) )
        {
          v44 = ++v16;
          v19 = v37 + 1;
          v46[v16] = *v37++;
          if ( CSB_TypeInfo_GetStackSize(v36 + *(_DWORD *)(v7 + 32)) > 1 )
          {
            v46[++v16] = *v19;
            v44 = v16;
            v37 = (const void **)(v19 + 1);
          }
          StackSize = CSB_TypeInfo_GetStackSize(v36 + *(_DWORD *)(v7 + 32));
        }
        else
        {
          qmemcpy(&v46[v16 + 1], *v37, CSB_TypeInfo_GetSizeInBytes());
          CSB_CallResourceDestructor(v43, *(_DWORD *)(*(_DWORD *)(v36 + *(_DWORD *)(v7 + 32) + 8) + 48), (void *)*v37++);
          v16 = CSB_TypeInfo_GetElementCount(v36 + *(_DWORD *)(v7 + 32)) + v44;
          v44 = v16;
          StackSize = CSB_TypeInfo_GetElementCount(v36 + *(_DWORD *)(v7 + 32));
        }
        v6 += StackSize;
        v20 = ++v41 < *(_DWORD *)(v7 + 36);
        v36 += 20;
      }
      while ( v20 );
      v12 = v45;
    }
    v11 = v38;
    v8 = (const void **)&v47;
  }
  *(_BYTE *)(a2 + 27) = 1;
  switch ( v40 )
  {
    case 2:
      LODWORD(v33) = Script_CallFunction2Params((int)v8, 4 * v6, v34);
      HIDWORD(v33) = v21;
      break;
    case 3:
      v33 = (unsigned int)Script_CallFunction3ParamsWithContext(
                            (int)v8,
                            4 * v6,
                            (int (__cdecl *)(int, int, int))v34,
                            (int)v11);
      break;
    case 4:
      LODWORD(v22) = Script_CallFunction1Param((int)v8, 4 * v6, (int (__cdecl *)(int))v34);
      goto LABEL_34;
    case 5:
      v23 = (__int64 **)(v8 - 1);
      *v23 = v11;
      LODWORD(v22) = Script_CallFunction1Param((int)v23, 4 * v6 + 4, (int (__cdecl *)(int))v34);
LABEL_34:
      v33 = v22;
      break;
    case 6:
      v33 = CSB_ScriptCall_InvokeWithStackUnwind1(v12, v8, 4 * v6, v34);
      break;
    case 7:
      v33 = (unsigned int)CSB_ScriptCall_InvokeWithStackUnwind0(
                            (int)v12,
                            (int)v8,
                            4 * v6,
                            (int (__cdecl *)(int))v34,
                            (int)v11);
      break;
    case 8:
      v33 = CSB_ScriptCall_InvokeWithStackUnwind1(
              v12,
              v8,
              4 * v6,
              *(_DWORD *)(*(_DWORD *)v12 + 4 * ((unsigned int)v34 >> 2)));
      break;
    case 9:
      v33 = (unsigned int)CSB_ScriptCall_InvokeWithStackUnwind0(
                            (int)v12,
                            (int)v8,
                            4 * v6,
                            *(int (__cdecl **)(int))(*(_DWORD *)v12 + 4 * ((unsigned int)v34 >> 2)),
                            (int)v11);
      break;
    case 10:
      LODWORD(v33) = Script_CallFunction3Params((int)v12, (int)v8, 4 * v6, (int (__cdecl *)(int, int, int))v34);
      HIDWORD(v33) = v24;
      break;
    case 11:
    case 13:
      v33 = (unsigned int)CSB_ScriptCall_InvokeWithStackUnwind4(
                            (int)v12,
                            (int)v8,
                            4 * v6,
                            (int (__cdecl *)(int, int, int, int))v34,
                            (int)v11);
      break;
    case 12:
      v33 = CSB_ScriptCall_InvokeWithStackUnwind3(v12, v8, 4 * v6, v34);
      break;
    default:
      CSB_HandleRuntimeError((CSB_ExecutionContext *)a2, aInvalidCalling);
      break;
  }
  *(_BYTE *)(a2 + 27) = 0;
  if ( !(unsigned __int8)CSB_Script_IsObjectValid(v7 + 12) || *(_BYTE *)(v7 + 28) )
  {
    v25 = *(_DWORD *)(v35 + 20);
    if ( *(_BYTE *)(v35 + 17) )
    {
      if ( v25 == 1 )
      {
        *(_DWORD *)(a2 + 48) = CSB_FloatConverter_PopFromFPUStack();
        goto LABEL_62;
      }
      *(_DWORD *)(a2 + 48) = CSB_FloatConverter_PopFromFPUStackAsDouble();
    }
    else
    {
      if ( v25 == 1 )
      {
        *(_DWORD *)(a2 + 48) = v33;
        goto LABEL_62;
      }
      v26 = HIDWORD(v33);
      *(_DWORD *)(a2 + 48) = v33;
    }
    *(_DWORD *)(a2 + 52) = v26;
    goto LABEL_62;
  }
  if ( *(_BYTE *)(v7 + 30) )
  {
    *(_DWORD *)(a2 + 128) = v33;
    if ( *(_BYTE *)(v35 + 44) && (_DWORD)v33 )
      CSB_ReleaseResource(v43, v33, *(_DWORD *)(*(_DWORD *)(v7 + 20) + 68));
    goto LABEL_62;
  }
  if ( *(_BYTE *)(v35 + 16) )
    goto LABEL_53;
  if ( *(_DWORD *)(v35 + 20) != 1 )
  {
    *v11 = v33;
LABEL_53:
    *(_DWORD *)(a2 + 128) = v11;
    goto LABEL_62;
  }
  *(_DWORD *)v11 = v33;
  *(_DWORD *)(a2 + 128) = v11;
LABEL_62:
  if ( *(_BYTE *)(v35 + 45) )
  {
    v27 = *(_DWORD *)(a2 + 80);
    v42 = v27;
    if ( v40 >= 6 && !a3 )
    {
      v27 += 4;
      v42 = v27;
    }
    v28 = 0;
    v29 = 0;
    v39 = 0;
    if ( *(int *)(v7 + 36) > 0 )
    {
      v30 = 0;
      while ( 1 )
      {
        if ( *(_BYTE *)(v29 + *(_DWORD *)(v35 + 32)) )
        {
          v31 = *(_DWORD *)(v27 + 4 * v28);
          if ( v31 )
          {
            CSB_ReleaseResource(v43, v31, *(_DWORD *)(*(_DWORD *)(v30 + *(_DWORD *)(v7 + 32) + 8) + 72));
            *(_DWORD *)(v27 + 4 * v28) = 0;
          }
        }
        if ( !(unsigned __int8)CSB_Script_IsObjectValid(v30 + *(_DWORD *)(v7 + 32))
          || (v32 = v30 + *(_DWORD *)(v7 + 32), *(_BYTE *)(v32 + 18))
          || *(_BYTE *)(v32 + 16) )
        {
          v28 += CSB_TypeInfo_GetStackSize(v30 + *(_DWORD *)(v7 + 32));
        }
        else
        {
          ++v28;
        }
        v29 = v39 + 1;
        v30 += 20;
        if ( ++v39 >= *(_DWORD *)(v7 + 36) )
          break;
        v27 = v42;
      }
    }
  }
  return v46[0];
}

int __thiscall Script_LoadResourceByID(_DWORD *this, int a2)
{
  return (int)CSB_AllocateResource((_DWORD *)this[4], *(_DWORD *)(*(_DWORD *)(this[100] + 4 * a2) + 48));
}

int __thiscall Script_PrepareExecution(_DWORD *this)
{
  int v2; // edi
  int v3; // eax
  int v4; // ecx
  _DWORD *v5; // eax
  int result; // eax
  int v7; // ebx
  int i; // eax

  v2 = this[15] - 6;
  v3 = this[14];
  v4 = *(_DWORD *)(v3 + 4 * v2);
  v5 = (_DWORD *)(v3 + 4 * v2);
  this[9] = v4;
  this[8] = v5[1];
  this[7] = v5[2];
  this[20] = v5[3];
  this[22] = v5[4];
  this[4] = v5[5];
  result = this[16];
  if ( v2 > result )
  {
    v7 = MemAlloc(4 * v2);
    result = this[14];
    if ( result )
    {
      if ( this[15] > v2 )
        this[15] = v2;
      for ( i = 0; i < this[15]; *(_DWORD *)(v7 + 4 * i - 4) = *(_DWORD *)(this[14] + 4 * i - 4) )
        ++i;
      result = MemFree(this[14]);
    }
    this[14] = v7;
    this[16] = v2;
  }
  this[15] = v2;
  return result;
}
/* Orphan comments:
Opcode 0x20: INT_TO_FLOAT - Convert integer to single-precision float
Opcode 0x21: FLOAT_ADD - Single-precision floating point addition
Opcode 0x22: FLOAT_SUB - Single-precision floating point subtraction
Opcode 0x23: FLOAT_MUL - Single-precision floating point multiplication
*/
// CSB stack frame management: dynamic stack allocation with overflow protection and multi-level stack expansion
int __thiscall CSB_PrepareStackFrame(CSB_ExecutionContext *this, void *scriptData, void *bytecode)
{
  void *stackPointer; // ebp
  int stackSize; // edi
  int v6; // eax
  int v7; // eax
  int v8; // edi
  int v9; // ebp
  int j; // eax
  _DWORD *v11; // ebp
  void *v12; // eax
  int result; // eax
  int i; // ecx
  _DWORD *v15; // edx
  void *v16; // edx
  void *v17; // [esp+10h] [ebp-4h]
  void *scriptDataa; // [esp+18h] [ebp+4h]

  CSB_ScriptEngine_PushState();
  stackPointer = this->stackPointer;
  stackSize = this->stackSize;
  this->bytecodeStart = bytecode;
  this->scriptData = scriptData;
  this->currentInstruction = (void *)*((_DWORD *)bytecode + 16);
  v17 = stackPointer;
  if ( (unsigned int)stackPointer - 4 * *((_DWORD *)bytecode + 28) - 8 >= *(_DWORD *)(*(_DWORD *)&this->padding3[27]
                                                                                    + 4 * stackSize) )
  {
LABEL_16:
    if ( this->stackPointer != stackPointer )
      qmemcpy(this->stackPointer, stackPointer, 4 * CSB_CalculateStackSize(bytecode));
    result = (int)this->bytecodeStart;
    this->stackBase = this->stackPointer;
    for ( i = 0; i < *(_DWORD *)(result + 92); result = (int)this->bytecodeStart )
    {
      v15 = (char *)this->stackBase - 4 * *(_DWORD *)(*(_DWORD *)(result + 88) + 4 * i++);
      *v15 = 0;
    }
  }
  else
  {
    while ( 1 )
    {
      v6 = *(_DWORD *)(*(_DWORD *)&this->padding1[8] + 12);
      if ( v6 )
      {
        if ( this->stackLevel * ((1 << (stackSize + 1)) - 1) > v6 )
          break;
      }
      v7 = *(_DWORD *)&this->padding3[31];
      this->stackSize = stackSize + 1;
      if ( v7 == stackSize + 1 )
      {
        scriptDataa = (void *)MemAlloc(4 * (this->stackLevel << (stackSize + 1)));
        if ( *(_DWORD *)&this->padding3[31] == *(_DWORD *)&this->padding3[35] )
        {
          v8 = 1 - (__int64)((double)*(int *)&this->padding3[35] * -1.5);
          v9 = MemAlloc(4 * v8);
          if ( *(_DWORD *)&this->padding3[27] )
          {
            if ( *(_DWORD *)&this->padding3[31] > v8 )
              *(_DWORD *)&this->padding3[31] = v8;
            for ( j = 0;
                  j < *(_DWORD *)&this->padding3[31];
                  *(_DWORD *)(v9 + 4 * j - 4) = *(_DWORD *)(*(_DWORD *)&this->padding3[27] + 4 * j - 4) )
            {
              ++j;
            }
            MemFree(*(_DWORD *)&this->padding3[27]);
          }
          *(_DWORD *)&this->padding3[27] = v9;
          *(_DWORD *)&this->padding3[35] = v8;
        }
        *(_DWORD *)(*(_DWORD *)&this->padding3[27] + 4 * (*(_DWORD *)&this->padding3[31])++) = scriptDataa;
      }
      stackSize = this->stackSize;
      v11 = (_DWORD *)(*(_DWORD *)&this->padding3[27] + 4 * stackSize);
      v12 = (void *)(*v11 + 4 * ((this->stackLevel << stackSize) - CSB_CalculateStackSize(bytecode)));
      this->stackPointer = v12;
      if ( (unsigned int)v12 - 4 * *((_DWORD *)bytecode + 28) - 8 >= *v11 )
      {
        stackPointer = v17;
        goto LABEL_16;
      }
    }
    v16 = this->stackPointer;
    this->executionLevel = 1;
    this->stackBase = v16;
    LOBYTE(result) = CSB_HandleRuntimeError(this, aStackOverflow);
  }
  return result;
}

int __thiscall Script_GetByteCode(_DWORD *this, unsigned __int16 a2)
{
  return *(_DWORD *)(this[76] + 4 * a2);
}

// Get script data object by encoded ID, extracts bits 16-25 as array index with bounds checking
int __thiscall scriptGetDataByEncodedId(_DWORD *this, int a2)
{
  int v2; // eax

  v2 = (a2 >> 16) & 0x3FF;
  if ( v2 < this[76] )
    return *(_DWORD *)(this[75] + 4 * v2);
  else
    return 0;
}

// CSB runtime error handler: processes exceptions like division by zero, null pointer access, stack overflow with detailed error reporting
char __thiscall CSB_HandleRuntimeError(CSB_ExecutionContext *this, const char *errorMessage)
{
  char result; // al
  _DWORD *bytecodeStart; // ecx
  void *currentInstruction; // edx
  int v6; // ecx
  char debugEnabled; // al

  result = this->debugEnabled;
  if ( !result )
  {
    this->state = 6;
    CSB_String_Assign((unsigned int *)&this->padding4[3], errorMessage);
    bytecodeStart = this->bytecodeStart;
    currentInstruction = this->currentInstruction;
    this[1].vtable = (void *)(bytecodeStart[14] | *((_DWORD *)this->scriptData + 7));
    v6 = CSB_BinarySearchDebugInfo(bytecodeStart, (int)currentInstruction - bytecodeStart[16]);
    *(_DWORD *)this[1].padding1 = v6 & 0xFFFFF;
    debugEnabled = this[1].debugEnabled;
    *(_DWORD *)&this[1].padding1[4] = v6 >> 20;
    if ( debugEnabled )
      CSB_ScriptEngine_ExecuteCall2((int)this);
    return Script_HandleException((Script *)this);
  }
  return result;
}
