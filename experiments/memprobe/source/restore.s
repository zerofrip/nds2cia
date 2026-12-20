    .arm
    .global restoreRegs
    .type restoreRegs, %function
@ restoreRegs(CpuRegisters *regs): resume the interrupted code with the (edited) register dump
@ CpuRegisters: r0-r12 at 0, sp 52, lr 56, pc 60, cpsr 64
restoreRegs:
    ldr r1, [r0, #64]
    msr cpsr_f, r1
    ldmia r0, {r0-r15}
