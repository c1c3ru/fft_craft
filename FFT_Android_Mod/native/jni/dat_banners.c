/* O jogo monta esses avisos letra por letra: uma lista de recortes do alfabeto que
 * fica no alto das folhas de objetivo (g2d.dat, registros 303-373). A rotina
 * 0x1483ac percorre de 0x385924[aviso] a 0x385924[aviso + 1]. Os limites não mudam:
 * as traduções não são mais longas e o que sobra vira espaço. A lista fica na área
 * de dados que a biblioteca já deixa gravável. */
#include "dat_banners.h"

#define PIECES 0x385930

struct piece {
    int16_t u, v, w, h, x, y;
};

static const struct letter {
    char name;
    uint8_t u, v, w, h;
} letters[] = {
    {'B', 1, 0, 15, 24}, {'C', 16, 0, 16, 24}, {'D', 33, 0, 16, 24}, {'E', 50, 0, 15, 24},
    {'G', 80, 0, 16, 24}, {'H', 97, 0, 16, 24}, {'I', 116, 0, 7, 24}, {'J', 129, 0, 13, 24},
    {'L', 162, 0, 14, 24}, {'N', 177, 0, 15, 23}, {'O', 192, 0, 17, 24}, {'P', 209, 0, 15, 24},
    {'R', 225, 0, 16, 24}, {'S', 1, 24, 15, 24}, {'T', 16, 24, 15, 24}, {'U', 33, 24, 15, 24},
    {'V', 48, 24, 16, 24}, {'W', 64, 24, 19, 24}, {'X', 83, 24, 15, 24}, {'!', 149, 24, 5, 24},
    {'A', 177, 24, 16, 24}, {'M', 196, 24, 17, 24}, {' ', 176, 48, 4, 24},
};

static const struct banner {
    uint8_t first, size; /* primeiro recorte na lista e quantos são */
    char english[20], portuguese[20];
} banners[] = {
#define BANNER(first, en, pt) {first, sizeof(en) - 1, en, pt}
    BANNER(0, "COMMENCE!", "LUTEM!"),
    BANNER(9, "THE BATTLE IS WON!", "BATALHA VENCIDA!"),
    BANNER(27, "BONUS COIN", "GIL EXTRA"),
    BANNER(46, "BATTLE TROPHIES", "RECOMPENSAS"),
    BANNER(61, "DESERTION THREAT", "PODE DESERTAR"),
    BANNER(77, "DESERTION", "ABANDONO"),
    BANNER(86, "DESERTED", "DESERTOU"),
    BANNER(94, "DESERTED", "DESERTOU"),
    BANNER(102, "JOINED", "ENTROU"),
};

#define COUNT(a) (sizeof(a) / sizeof((a)[0]))

static const struct letter *find(char name) {
    for (unsigned i = 0; i < COUNT(letters); i++)
        if (letters[i].name == name) return &letters[i];
    return 0;
}

int fft_banners_install(uintptr_t base) {
    struct piece *pieces = (struct piece *)(base + PIECES);

    for (unsigned b = 0; b < COUNT(banners); b++) {
        const struct piece *old = pieces + banners[b].first;
        for (const char *c = banners[b].portuguese; *c; c++)
            if (!find(*c)) return -1;
        for (const char *c = banners[b].english; *c; c++, old++) {
            const struct letter *l = find(*c);
            if (!l || old->u != l->u || old->v != l->v || old->w != l->w || old->h != l->h)
                return -1;
        }
    }
    for (unsigned b = 0; b < COUNT(banners); b++) {
        struct piece *new = pieces + banners[b].first;
        const char *c = banners[b].portuguese;
        int16_t y = new->y, x = 0;
        for (const char *p = c; *p; p++) x += find(*p)->w;
        x = -(x / 2);
        for (int left = banners[b].size; left; left--, new++) {
            const struct letter *l = find(*c ? *c++ : ' ');
            *new = (struct piece){l->u, l->v, l->w, l->h, x, y};
            x += l->w;
        }
    }
    return 0;
}
