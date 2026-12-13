/* Emulator only. No interrupt table or hardware initialization. */
ENTRY(start)
MEMORY {
    ROM (rx) : ORIGIN = 0, LENGTH = 128K
    RAM (rw) : ORIGIN = 0x20000000, LENGTH = 32K
}
SECTIONS {
    .text : { KEEP(*(.vectors)) *(.text*) *(.rodata*) } > ROM
    .data : { *(.data*) } > RAM
    .bss (NOLOAD) : { *(.bss*) *(COMMON) } > RAM
    ASSERT(SIZEOF(.data) == 0, "No runtime data loader")
}
