/* Whole image in SRAM; kept inside the first 16 KB, which every RA6E2 part has. */
ENTRY(_start)
MEMORY { RAM (rwx) : ORIGIN = 0x20000000, LENGTH = 16K }
SECTIONS
{
    .result 0x20000000 : { KEEP(*(.result)) } > RAM
    .text   0x20000800 : { *(.text*) *(.rodata*) } > RAM
    .data   : { *(.data*) } > RAM
    .bss    (NOLOAD) : { __bss_start__ = .; *(.bss*) *(COMMON) . = ALIGN(4); __bss_end__ = .; } > RAM
    __stack_top__ = ORIGIN(RAM) + LENGTH(RAM);
}
