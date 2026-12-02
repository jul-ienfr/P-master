cmake_minimum_required(VERSION 3.13)

# Firmware carte d'injection — RP2040 + TinyUSB (spec 021, T020–T023).
#
# Prérequis (voir README.md) :
#   - Pico SDK 2.x (PICO_SDK_PATH) ;
#   - arm-none-eabi-gcc ;
#   - cmake >= 3.13.
#
# Ce firmware n'est pas compilé en CI : la chaîne ARM n'y est pas installée.
# La cohérence de son protocole avec `src/bot/input/protocol.py` est vérifiée
# par `tests/test_firmware_protocol_sync.py`.

include($ENV{PICO_SDK_PATH}/external/pico_sdk_init.cmake)

project(pico_hid C CXX ASM)
set(CMAKE_C_STANDARD 11)

pico_sdk_init()

add_executable(pico_hid
    src/main.c
)

# TinyUSB est fourni par le SDK ; `pico_enable_stdio_usb` est désactivé : la
# carte s'énumère comme HID composite, pas comme port série console.
pico_enable_stdio_usb(pico_hid 0)
pico_enable_stdio_uart(pico_hid 1)

target_link_libraries(pico_hid
    pico_stdlib
    tinyusb_device
    tinyusb_board
    hardware_gpio
)

pico_add_extra_outputs(pico_hid)

# Variante réseau (T023) : Pico W pour UDP. Activée seulement si le SDK expose
# les bibliothèques Wi-Fi.
if(TARGET pico_cyw43_arch)
    target_link_libraries(pico_hid pico_cyw43_arch_none)
    target_compile_definitions(pico_hid PRIVATE PICO_HID_WIFI=1)
endif()