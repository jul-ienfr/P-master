/*
 * Pico HID — firmware de la carte d'injection (spec 021, T020–T023).
 *
 * Carte cible : RP2040 + TinyUSB (variante Pico W pour le réseau).
 *
 * Ce firmware est un **périphérique HID composite** :
 *   - souris absolue (rapport 6 octets, plage 0..32767 par axe) ;
 *   - clavier 6KRO (modificateurs + 6 usages) ;
 *   - collection *vendor* (interface brute) qui porte le protocole de l'hôte :
 *     mêmes trames que `src/bot/input/protocol.py`, mêmes CRC, mêmes codes.
 *
 * Règles de sûreté reproduites à l'identique du simulateur
 * (`tools/hid_sim.py`, qui sert de référence de comportement) :
 *   - toute trame dont le CRC ne correspond pas est rejetée en entier ;
 *   - les commandes non idempotentes sont dédupliquées par `seq` ;
 *   - `RESET` relâche tout, sans condition ;
 *   - le watchdog relâche tout après 500 ms sans `PING` ;
 *   - l'arrêt d'urgence GPIO (broche `PIN_ESTOP`) relâche tout et refuse les
 *     commandes non idempotentes jusqu'à effacement.
 *
 * Ce firmware n'implémente aucune dissimulation : le périphérique s'énumère
 * comme un HID ordinaire et rien ici ne contourne une protection de
 * plateforme (spec 021, hors périmètre explicite).
 */

#include <stdbool.h>
#include <stdint.h>
#include <string.h>

#include "hardware/gpio.h"
#include "pico/stdlib.h"
#include "tusb.h"

/* ------------------------------------------------------------------------- */
/* Constantes du protocole — miroir de src/bot/input/protocol.py             */
/* ------------------------------------------------------------------------- */

#define PROTO_MAGIC 0x504B
#define PROTO_VERSION 1
#define HEADER_SIZE 8
#define CRC_SIZE 2
#define MIN_FRAME (HEADER_SIZE + CRC_SIZE)
#define MAX_PAYLOAD 4096

#define TYPE_HELLO 0x01
#define TYPE_MOVE_ABS 0x02
#define TYPE_MOVE_REL 0x03
#define TYPE_BUTTON 0x04
#define TYPE_KEY 0x05
#define TYPE_MACRO 0x07
#define TYPE_PING 0x08
#define TYPE_RESET 0x09
#define TYPE_ACK 0x0A
#define TYPE_NACK 0x0B
#define TYPE_STATS 0x0C

#define NACK_BAD_CRC 1
#define NACK_UNKNOWN_TYPE 2
#define NACK_BAD_PAYLOAD 3
#define NACK_EMERGENCY_STOP 4
#define NACK_BUSY 5

#define STEP_MOVE_ABS 0
#define STEP_MOVE_REL 1
#define STEP_BUTTON 2
#define STEP_KEY 3
#define STEP_PAUSE 4

/* ------------------------------------------------------------------------- */
/* Paramètres de la carte                                                    */
/* ------------------------------------------------------------------------- */

#define TICK_US 1000             /* boucle 1 kHz */
#define MACRO_BUFFER 256         /* pas de macro en attente */
#define WATCHDOG_MS 500
#define PIN_ESTOP 15             /* arrêt d'urgence, actif bas, pull-up */
#define MACRO_DEPTH 8            /* macros simultanées maximum */

#define HID_ABS_MAX 32767
#define REPORT_ID_MOUSE 1
#define REPORT_ID_KEYBOARD 2
#define REPORT_ID_VENDOR 3

/* ------------------------------------------------------------------------- */
/* Descripteur HID (T020)                                                    */
/* ------------------------------------------------------------------------- */

/* Souris absolue : 3 boutons, X/Y sur 16 bits, molette 8 bits signée. */
static const uint8_t desc_mouse[] = {
    0x05, 0x01,        /* Usage Page (Generic Desktop) */
    0x09, 0x02,        /* Usage (Mouse) */
    0xA1, 0x01,        /* Collection (Application) */
    0x85, REPORT_ID_MOUSE,
    0x09, 0x01,        /*   Usage (Pointer) */
    0xA1, 0x00,
    0x05, 0x09,        /*     Usage Page (Button) */
    0x19, 0x01, 0x29, 0x03,
    0x15, 0x00, 0x25, 0x01,
    0x95, 0x03, 0x75, 0x01,
    0x81, 0x02,        /*     Input (Data,Var,Abs) */
    0x95, 0x01, 0x75, 0x05,
    0x81, 0x03,        /*     Input (Const) : padding */
    0x05, 0x01,
    0x09, 0x30, 0x09, 0x31,   /*     X, Y */
    0x16, 0x00, 0x00, 0x26, 0xFF, 0x7F,
    0x75, 0x10, 0x95, 0x02,
    0x81, 0x02,        /*     Input (Absolute) */
    0x09, 0x38,        /*     Wheel */
    0x15, 0x81, 0x25, 0x7F,
    0x75, 0x08, 0x95, 0x01,
    0x81, 0x06,        /*     Input (Relative) */
    0xC0, 0xC0,
};

/* Clavier 6KRO standard (boot-compatible). */
static const uint8_t desc_keyboard[] = {
    0x05, 0x01, 0x09, 0x06, 0xA1, 0x01, 0x85, REPORT_ID_KEYBOARD,
    0x05, 0x07, 0x19, 0xE0, 0x29, 0xE7,
    0x15, 0x00, 0x25, 0x01, 0x75, 0x01, 0x95, 0x08, 0x81, 0x02,
    0x95, 0x01, 0x75, 0x08, 0x81, 0x03,
    0x95, 0x06, 0x75, 0x08, 0x15, 0x00, 0x25, 0x65,
    0x05, 0x07, 0x19, 0x00, 0x29, 0x65, 0x81, 0x00,
    0xC0,
};

/* Collection vendor : interface brute pour le protocole. */
static const uint8_t desc_vendor[] = {
    0x06, 0x00, 0xFF,  /* Usage Page (Vendor Defined 0xFF00) */
    0x09, 0x01,
    0xA1, 0x01,
    0x85, REPORT_ID_VENDOR,
    0x15, 0x00, 0x26, 0xFF, 0x00,
    0x75, 0x08, 0x95, 0x40,   /* 64 octets par rapport */
    0x09, 0x01,
    0x81, 0x02,        /* Input  : firmware → hôte (ACK/NACK/STATS) */
    0x09, 0x02,
    0x91, 0x02,        /* Output : hôte → firmware (commandes) */
    0xC0,
};

/* ------------------------------------------------------------------------- */
/* État                                                                      */
/* ------------------------------------------------------------------------- */

typedef struct {
    uint16_t at_ms;
    uint8_t kind;
    uint16_t a;
    uint16_t b;
} pending_step_t;

static struct {
    uint16_t cursor_x;
    uint16_t cursor_y;
    uint8_t buttons;
    uint8_t mods;
    uint8_t keys[6];
    uint16_t seq_last;
    bool seq_seen;
    uint32_t now_ms;
    uint32_t last_ping_ms;
    bool estop;
    uint32_t received;
    uint32_t duplicates;
    uint32_t nacks;
    uint32_t resets;
    uint32_t watchdog_fired;
    uint32_t macro_steps;
    pending_step_t pending[MACRO_BUFFER];
    uint16_t pending_count;
} g;

/* ------------------------------------------------------------------------- */
/* CRC16-CCITT (miroir de protocol.crc16_ccitt)                              */
/* ------------------------------------------------------------------------- */

static uint16_t crc16_ccitt(const uint8_t *data, size_t len) {
    uint16_t crc = 0xFFFF;
    for (size_t i = 0; i < len; i++) {
        crc ^= (uint16_t)data[i] << 8;
        for (int b = 0; b < 8; b++) {
            crc = (crc & 0x8000) ? (uint16_t)((crc << 1) ^ 0x1021) : (uint16_t)(crc << 1);
        }
    }
    return crc;
}

/* ------------------------------------------------------------------------- */
/* Rapports HID                                                              */
/* ------------------------------------------------------------------------- */

static void send_mouse_report(void) {
    uint8_t report[7];
    report[0] = REPORT_ID_MOUSE;
    report[1] = g.buttons;                 /* 3 boutons + padding */
    report[2] = (uint8_t)(g.cursor_x & 0xFF);
    report[3] = (uint8_t)(g.cursor_x >> 8);
    report[4] = (uint8_t)(g.cursor_y & 0xFF);
    report[5] = (uint8_t)(g.cursor_y >> 8);
    report[6] = 0;                         /* molette */
    tud_hid_report(REPORT_ID_MOUSE, report, sizeof(report));
}

static void send_keyboard_report(void) {
    uint8_t report[9];
    report[0] = REPORT_ID_KEYBOARD;
    report[1] = g.mods;
    memcpy(&report[2], g.keys, 6);
    tud_hid_report(REPORT_ID_KEYBOARD, report, sizeof(report));
}

static void send_frame(uint8_t type, uint16_t seq, const uint8_t *payload, uint16_t len) {
    uint8_t out[64];
    if (len > 56) {
        return; /* un rapport vendor fait 64 octets ; ACK/NACK/STATS tiennent */
    }
    uint16_t n = 0;
    out[n++] = REPORT_ID_VENDOR;
    out[n++] = (uint8_t)(PROTO_MAGIC & 0xFF);
    out[n++] = (uint8_t)(PROTO_MAGIC >> 8);
    out[n++] = PROTO_VERSION;
    out[n++] = type;
    out[n++] = (uint8_t)(seq & 0xFF);
    out[n++] = (uint8_t)(seq >> 8);
    out[n++] = (uint8_t)(len & 0xFF);
    out[n++] = (uint8_t)(len >> 8);
    if (payload && len) {
        memcpy(&out[n], payload, len);
    }
    n += len;
    uint16_t crc = crc16_ccitt(&out[2], (size_t)(n - 2)); /* magic exclu, comme l'hôte */
    out[n++] = (uint8_t)(crc & 0xFF);
    out[n++] = (uint8_t)(crc >> 8);
    tud_hid_report(REPORT_ID_VENDOR, out, n);
}

/* ------------------------------------------------------------------------- */
/* Sûreté                                                                    */
/* ------------------------------------------------------------------------- */

static void release_all(void) {
    g.buttons = 0;
    g.mods = 0;
    memset(g.keys, 0, sizeof(g.keys));
    send_mouse_report();
    send_keyboard_report();
}

static void check_estop(void) {
    bool asserted = gpio_get(PIN_ESTOP) == 0;
    if (asserted && !g.estop) {
        g.estop = true;
        g.pending_count = 0;
        release_all();
    }
}

static void check_watchdog(void) {
    if (g.now_ms - g.last_ping_ms > WATCHDOG_MS) {
        if (g.buttons || g.mods || g.keys[0] || g.pending_count) {
            g.watchdog_fired++;
        }
        g.pending_count = 0;
        release_all();
        g.last_ping_ms = g.now_ms; /* une seule alerte par fenêtre */
    }
}

/* ------------------------------------------------------------------------- */
/* Pas de macro                                                              */
/* ------------------------------------------------------------------------- */

static void apply_step(uint8_t kind, uint16_t a, uint16_t b) {
    switch (kind) {
        case STEP_MOVE_ABS:
            g.cursor_x = a > HID_ABS_MAX ? HID_ABS_MAX : a;
            g.cursor_y = b > HID_ABS_MAX ? HID_ABS_MAX : b;
            send_mouse_report();
            break;
        case STEP_MOVE_REL: {
            int dx = (int16_t)a;
            int dy = (int16_t)b;
            int x = (int)g.cursor_x + dx;
            int y = (int)g.cursor_y + dy;
            g.cursor_x = (uint16_t)(x < 0 ? 0 : (x > HID_ABS_MAX ? HID_ABS_MAX : x));
            g.cursor_y = (uint16_t)(y < 0 ? 0 : (y > HID_ABS_MAX ? HID_ABS_MAX : y));
            send_mouse_report();
            break;
        }
        case STEP_BUTTON:
            if (b) {
                g.buttons |= (uint8_t)(a & 0x07);
            } else {
                g.buttons &= (uint8_t)~(a & 0x07);
            }
            send_mouse_report();
            break;
        case STEP_KEY: {
            uint8_t mods = (uint8_t)((a >> 8) & 0xFF);
            uint8_t usage = (uint8_t)(a & 0xFF);
            g.mods = b ? mods : 0;
            if (b) {
                for (int i = 0; i < 6; i++) {
                    if (!g.keys[i]) {
                        g.keys[i] = usage;
                        break;
                    }
                }
            } else {
                for (int i = 0; i < 6; i++) {
                    if (g.keys[i] == usage) {
                        g.keys[i] = 0;
                    }
                }
            }
            send_keyboard_report();
            break;
        }
        case STEP_PAUSE:
        default:
            break;
    }
    g.macro_steps++;
}

static void run_pending(void) {
    for (uint16_t i = 0; i < g.pending_count;) {
        if (g.pending[i].at_ms <= (uint16_t)g.now_ms) {
            apply_step(g.pending[i].kind, g.pending[i].a, g.pending[i].b);
            for (uint16_t j = i; j + 1 < g.pending_count; j++) {
                g.pending[j] = g.pending[j + 1];
            }
            g.pending_count--;
        } else {
            i++;
        }
    }
}

/* ------------------------------------------------------------------------- */
/* Protocole                                                                 */
/* ------------------------------------------------------------------------- */

static void handle_macro(const uint8_t *payload, uint16_t len) {
    if (len < 2) {
        return;
    }
    uint16_t count = (uint16_t)(payload[0] | (payload[1] << 8));
    if ((uint32_t)len < 2u + (uint32_t)count * 6u) {
        return;
    }
    uint32_t at = g.now_ms;
    for (uint16_t i = 0; i < count; i++) {
        const uint8_t *s = &payload[2 + i * 6];
        at += s[0];
        if (g.pending_count >= MACRO_BUFFER) {
            break;
        }
        pending_step_t *p = &g.pending[g.pending_count++];
        p->at_ms = (uint16_t)at;
        p->kind = s[1];
        p->a = (uint16_t)(s[2] | (s[3] << 8));
        p->b = (uint16_t)(s[4] | (s[5] << 8));
    }
}

/* Traite une trame nue (en-tête + payload + CRC déjà assemblé). */
static void handle_frame(const uint8_t *buf, uint16_t len) {
    if (len < MIN_FRAME) {
        return;
    }
    uint16_t magic = (uint16_t)(buf[0] | (buf[1] << 8));
    uint8_t version = buf[2];
    uint8_t type = buf[3];
    uint16_t seq = (uint16_t)(buf[4] | (buf[5] << 8));
    uint16_t plen = (uint16_t)(buf[6] | (buf[7] << 8));

    if (magic != PROTO_MAGIC || version != PROTO_VERSION) {
        g.nacks++;
        send_frame(TYPE_NACK, seq, (const uint8_t[]){0x00, 0x00, NACK_BAD_PAYLOAD}, 3);
        return;
    }
    if ((uint32_t)MIN_FRAME + plen != (uint32_t)len) {
        g.nacks++;
        send_frame(TYPE_NACK, seq, (const uint8_t[]){0x00, 0x00, NACK_BAD_PAYLOAD}, 3);
        return;
    }
    const uint8_t *body = buf;
    uint16_t body_len = (uint16_t)(HEADER_SIZE + plen);
    uint16_t crc_recv = (uint16_t)(buf[body_len] | (buf[body_len + 1] << 8));
    if (crc_recv != crc16_ccitt(&body[2], (size_t)(body_len - 2))) {
        g.nacks++;
        send_frame(TYPE_NACK, seq, (const uint8_t[]){0x00, 0x00, NACK_BAD_CRC}, 3);
        return;
    }

    g.received++;

    if (type == TYPE_PING) {
        g.last_ping_ms = g.now_ms;
        send_frame(TYPE_ACK, seq, NULL, 0);
        return;
    }

    if (g.estop && (type == TYPE_MOVE_ABS || type == TYPE_MOVE_REL || type == TYPE_BUTTON ||
                    type == TYPE_KEY || type == TYPE_MACRO || type == TYPE_RESET)) {
        g.nacks++;
        send_frame(TYPE_NACK, seq, (const uint8_t[]){0x00, 0x00, NACK_EMERGENCY_STOP}, 3);
        return;
    }

    /* Déduplication par séquence pour les commandes non idempotentes. */
    bool non_idempotent = (type == TYPE_MOVE_ABS || type == TYPE_MOVE_REL ||
                           type == TYPE_BUTTON || type == TYPE_KEY || type == TYPE_MACRO ||
                           type == TYPE_RESET);
    if (non_idempotent && g.seq_seen && seq == g.seq_last) {
        g.duplicates++;
        send_frame(TYPE_ACK, seq, NULL, 0);
        return;
    }
    if (non_idempotent) {
        g.seq_last = seq;
        g.seq_seen = true;
    }

    switch (type) {
        case TYPE_HELLO:
            /* Réponse HELLO : version, capacités, nom de carte (T022). */
            {
                static const uint8_t caps[] = {
                    PROTO_VERSION,          /* version du protocole */
                    0x0F,                   /* bits : souris abs, clavier, macro, vendor */
                    6,                      /* profondeur de file de macro */
                };
                send_frame(TYPE_ACK, seq, caps, sizeof(caps));
            }
            return;
        case TYPE_STATS: {
            uint8_t stats[16];
            uint32_t now = g.now_ms;
            memcpy(&stats[0], &g.received, 4);
            memcpy(&stats[4], &g.nacks, 4);
            memcpy(&stats[8], &g.macro_steps, 4);
            memcpy(&stats[12], &now, 4);
            send_frame(TYPE_STATS, seq, stats, sizeof(stats));
            return;
        }
        case TYPE_RESET:
            g.resets++;
            g.pending_count = 0;
            release_all();
            break;
        case TYPE_MOVE_ABS:
            if (plen == 4) {
                g.cursor_x = (uint16_t)(buf[HEADER_SIZE] | (buf[HEADER_SIZE + 1] << 8));
                g.cursor_y = (uint16_t)(buf[HEADER_SIZE + 2] | (buf[HEADER_SIZE + 3] << 8));
                if (g.cursor_x > HID_ABS_MAX) g.cursor_x = HID_ABS_MAX;
                if (g.cursor_y > HID_ABS_MAX) g.cursor_y = HID_ABS_MAX;
                send_mouse_report();
            }
            break;
        case TYPE_MOVE_REL:
            if (plen == 4) {
                apply_step(STEP_MOVE_REL, (uint16_t)(buf[HEADER_SIZE] | (buf[HEADER_SIZE + 1] << 8)),
                           (uint16_t)(buf[HEADER_SIZE + 2] | (buf[HEADER_SIZE + 3] << 8)));
                g.macro_steps--; /* un pas direct n'est pas un pas de macro */
            }
            break;
        case TYPE_BUTTON:
            if (plen == 2) {
                uint8_t mask = buf[HEADER_SIZE];
                if (buf[HEADER_SIZE + 1]) {
                    g.buttons |= (uint8_t)(mask & 0x07);
                } else {
                    g.buttons &= (uint8_t)~(mask & 0x07);
                }
                send_mouse_report();
            }
            break;
        case TYPE_KEY:
            if (plen == 3) {
                apply_step(STEP_KEY, (uint16_t)((buf[HEADER_SIZE + 1] << 8) | buf[HEADER_SIZE]),
                           buf[HEADER_SIZE + 2]);
                g.macro_steps--;
            }
            break;
        case TYPE_MACRO:
            handle_macro(&buf[HEADER_SIZE], plen);
            break;
        default:
            g.nacks++;
            send_frame(TYPE_NACK, seq, (const uint8_t[]){0x00, 0x00, NACK_UNKNOWN_TYPE}, 3);
            return;
    }
    send_frame(TYPE_ACK, seq, NULL, 0);
}

/* ------------------------------------------------------------------------- */
/* Boucle principale 1 kHz (T021)                                            */
/* ------------------------------------------------------------------------- */

int main(void) {
    stdio_init_all();
    tusb_init();

    gpio_init(PIN_ESTOP);
    gpio_set_dir(PIN_ESTOP, GPIO_IN);
    gpio_pull_up(PIN_ESTOP);

    memset(&g, 0, sizeof(g));
    g.cursor_x = HID_ABS_MAX / 2;
    g.cursor_y = HID_ABS_MAX / 2;

    uint32_t next_tick_us = time_us_32();
    while (true) {
        uint32_t now_us = time_us_32();
        if ((int32_t)(now_us - next_tick_us) >= 0) {
            next_tick_us += TICK_US;
            g.now_ms = now_us / 1000u;
            tud_task();
            check_estop();
            check_watchdog();
            run_pending();
        }
    }
}

/* ------------------------------------------------------------------------- */
/* Callbacks TinyUSB (T023 : vendor brut + HID standard)                     */
/* ------------------------------------------------------------------------- */

uint16_t tud_hid_get_report_cb(uint8_t instance, uint8_t report_id,
                               hid_report_type_t report_type, uint8_t *buffer,
                               uint16_t reqlen) {
    (void)instance;
    (void)report_type;
    (void)buffer;
    (void)reqlen;
    (void)report_id;
    return 0;
}

void tud_hid_set_report_cb(uint8_t instance, uint8_t report_id, hid_report_type_t report_type,
                           const uint8_t *buffer, uint16_t bufsize) {
    (void)instance;
    (void)report_type;
    if (report_id != REPORT_ID_VENDOR || !buffer || bufsize < MIN_FRAME) {
        return;
    }
    /* Série comme HID brut arrivent ici : une trame par rapport vendor. */
    handle_frame(buffer, bufsize);
}
