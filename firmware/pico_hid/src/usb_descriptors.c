// Configuration USB du périphérique (TinyUSB, spec 021 T020).
//
// La carte est un HID composite à trois interfaces : souris absolue, clavier
// 6KRO et collection vendor. Un seul numéro de périphérique, une seule
// énumération.

#include "tusb.h"

#define USB_VID 0x1209  // pid.codes — VID communautaire, à remplacer si un VID propre est obtenu
#define USB_PID 0x5048  // "PH" — Pico HID
#define USB_BCD 0x0100

static tusb_desc_device_t const desc_device = {
    .bLength = sizeof(tusb_desc_device_t),
    .bDescriptorType = TUSB_DESC_DEVICE,
    .bcdUSB = 0x0200,
    .bDeviceClass = TUSB_CLASS_MISC,
    .bDeviceSubClass = MISC_SUBCLASS_COMMON,
    .bDeviceProtocol = MISC_PROTOCOL_IAD,
    .bMaxPacketSize0 = CFG_TUD_ENDPOINT0_SIZE,
    .idVendor = USB_VID,
    .idProduct = USB_PID,
    .bcdDevice = USB_BCD,
    .iManufacturer = 0x01,
    .iProduct = 0x02,
    .iSerialNumber = 0x03,
    .bNumConfigurations = 0x01,
};

uint8_t const *tud_descriptor_device_cb(void) {
    return (uint8_t const *)&desc_device;
}

// Configuration composite : 1 interface HID souris + 1 clavier + 1 vendor.
// Le rapport vendor fait 64 octets, ce qui borne une trame protocole à
// 56 octets de payload (voir `handle_frame` dans main.c).
#define EPNUM_HID 0x81

static uint8_t const desc_configuration[] = {
    // Config
    9, TUSB_DESC_CONFIGURATION, U16_TO_U8S_LE(9 + 9 + 9 + 9 + 7 + 7 + 7 + 7),
    3, 1, 0, TUSB_ITF_ASSOCIATION, 0x80, 250,

    // IAD : HID souris + clavier
    8, TUSB_DESC_INTERFACE_ASSOCIATION, 0, 2, TUSB_CLASS_HID, 0x00, 0x00, 0,

    // Interface 0 : HID
    9, TUSB_DESC_INTERFACE, 0, 0, 1, TUSB_CLASS_HID, HID_SUBCLASS_NONE, HID_PROTOCOL_NONE, 0,
    9, HID_DESC_TYPE_HID, U16_TO_U8S_LE(0x0111), 0, 1, HID_DESC_TYPE_REPORT, U16_TO_U8S_LE(0),
    7, TUSB_DESC_ENDPOINT, EPNUM_HID, TUSB_XFER_INTERRUPT, U16_TO_U8S_LE(64), 1,

    // Interface 1 : HID keyboard
    9, TUSB_DESC_INTERFACE, 1, 0, 1, TUSB_CLASS_HID, HID_SUBCLASS_NONE, HID_PROTOCOL_NONE, 0,
    9, HID_DESC_TYPE_HID, U16_TO_U8S_LE(0x0111), 0, 1, HID_DESC_TYPE_REPORT, U16_TO_U8S_LE(0),
    7, TUSB_DESC_ENDPOINT, (uint8_t)(EPNUM_HID + 1), TUSB_XFER_INTERRUPT, U16_TO_U8S_LE(16), 1,

    // Interface 2 : vendor (protocol)
    9, TUSB_DESC_INTERFACE, 2, 0, 1, TUSB_CLASS_HID, HID_SUBCLASS_NONE, HID_PROTOCOL_NONE, 0,
    9, HID_DESC_TYPE_HID, U16_TO_U8S_LE(0x0111), 0, 1, HID_DESC_TYPE_REPORT, U16_TO_U8S_LE(0),
    7, TUSB_DESC_ENDPOINT, (uint8_t)(EPNUM_HID + 2), TUSB_XFER_INTERRUPT, U16_TO_U8S_LE(64), 1,
};

uint8_t const *tud_descriptor_configuration_cb(uint8_t index) {
    (void)index;
    return desc_configuration;
}

// Les descripteurs de rapport vivent dans main.c ; ce fichier ne fait que
// déclarer le périphérique et sa configuration composite.
uint8_t const *tud_hid_descriptor_report_cb(uint8_t instance);
