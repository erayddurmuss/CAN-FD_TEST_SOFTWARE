/* STM32H753VIT6 standalone boot from Bank 1. Stack and CPU-only data in
   DTCM, as in EWARM/stm32h753xx_flash.icf. DMA buffers need a separate bank.
   Symbol names match ST's GCC startup_stm32h753xx.s. */
ENTRY(Reset_Handler)
MEMORY {
    FLASH (rx)  : ORIGIN = 0x08000000, LENGTH = 2048K
    DTCM (xrw)  : ORIGIN = 0x20000000, LENGTH = 128K
}
_estack = ORIGIN(DTCM) + LENGTH(DTCM);
SECTIONS {
    .isr_vector : { KEEP(*(.isr_vector)) } > FLASH
    .text : {
        *(.text* .rodata* .glue_7 .glue_7t)
        KEEP(*(.init))
        KEEP(*(.fini))
        . = ALIGN(4);
    } > FLASH
    .ARM.extab : { *(.ARM.extab*) } > FLASH
    .ARM.exidx : {
        __exidx_start = .;
        *(.ARM.exidx*)
        __exidx_end = .;
    } > FLASH
    .preinit_array (READONLY) : {
        __preinit_array_start = .;
        KEEP(*(.preinit_array*))
        __preinit_array_end = .;
    } > FLASH
    .init_array (READONLY) : {
        __init_array_start = .;
        KEEP(*(SORT(.init_array.*)))
        KEEP(*(.init_array))
        __init_array_end = .;
    } > FLASH
    .fini_array (READONLY) : {
        __fini_array_start = .;
        KEEP(*(SORT(.fini_array.*)))
        KEEP(*(.fini_array))
        __fini_array_end = .;
    } > FLASH
    _sidata = LOADADDR(.data);
    .data : {
        . = ALIGN(4);
        _sdata = .;
        *(.data* .RamFunc*)
        . = ALIGN(4);
        _edata = .;
    } > DTCM AT> FLASH
    .bss (NOLOAD) : {
        . = ALIGN(4);
        _sbss = .;
        *(.bss* COMMON)
        . = ALIGN(8);
        _ebss = .;
        _end = .;
        end = .;
    } > DTCM
    ASSERT(ADDR(.isr_vector) == ORIGIN(FLASH), "Vectors not at boot address")
    ASSERT(_sidata % 4 == 0, "Unaligned startup copy source")
    ASSERT(_ebss + 8192 <= _estack, "Less than 8 KiB free for main stack")
}
