/* Test hooks: observation by default; FFT_RAW_BOUNDED opts into RAW decoding. */
#ifndef FFT_DAT_DIAG_H
#define FFT_DAT_DIAG_H
#include <stdint.h>

void fft_diag_install(uintptr_t base);

#ifdef FFT_RAW_BOUNDED
/* Experimental RAW route; caller must be one of the two verified BL returns. */
int fft_dat_decode_raw(void *dat, int index, void *dst, unsigned mode,
                       uintptr_t caller);
#endif

#ifdef FFT_DIAG_ALLOC
/* #570 item 3: exercise the real _ZdlPv/_Znaj wrappers with edge-case
 * inputs (null delete, zero-size new[], an impossible new[] size) and log
 * every step. See dat_diag_alloc.c for what each case proves and why the
 * last one is deliberately left uncaught. */
void fft_diag_alloc_test(uintptr_t base);
#endif

#ifdef FFT_DIAG_ICONDRAW
/* #882 probe: log the (x,y,id) seen at each distinct call site of the
 * low-level icon/sprite draw primitive, to find which one draws the stray
 * Square Enix logo fragment. See dat_diag_icondraw.c. */
void fft_diag_icondraw_install(uintptr_t base);
#endif

#ifdef FFT_DIAG_FBOWRAP
/* #882 candidate fix: force CLAMP_TO_EDGE on the FBO render-target texture's
 * wrap mode, to test whether GL_REPEAT wraparound sampling on that
 * non-power-of-two texture is the source of the stray logo fragment. See
 * dat_diag_fbowrap.c. */
void fft_diag_fbowrap_install(uintptr_t base);
#endif

#ifdef FFT_DIAG_SQEXBANNER
/* #882 probe: log the (x,y,id) and icon-0x2a state at the three draw calls
 * inside the "SQEX Bridge" official-site banner's sprite routine
 * (FUN_002c7ce4), confirmed on device as the tappable stray fragment. See
 * dat_diag_sqexbanner.c. */
void fft_diag_sqexbanner_install(uintptr_t base);
#endif

#ifdef FFT_DIAG_SETTINGSICON
/* #882 probe: log iOS_getV2Icon(0x2e) and SettingsBundle_IsLeftHand() at
 * their exact call sites in Main_FrameMove -- the real gate for the
 * settings/link touch hotspot the user actually tapped. See
 * dat_diag_settingsicon.c. */
void fft_diag_settingsicon_install(uintptr_t base);
#endif

#ifdef FFT_DIAG_CRECTRECT
/* #882 probe: log the pixel rect Main_Init assigns to CRECT region 0x29.
 * See dat_diag_crectrect.c. */
void fft_diag_crectrect_install(uintptr_t base);
#endif

#ifdef FFT_DIAG_RETINA4INCH
/* #882 probe: log iOS_getV2Icon(0x21), CAPP_INFO::IsDeviceiPhoneRetina4inch()
 * and iOS_getV2Icon(0x22) at their exact call sites in Main_FrameRender --
 * an inline sprite-draw block (unrelated to the settings/link CRECT button)
 * positioned at m_iScreenW-0x58, matching the fragment's corner. See
 * dat_diag_retina4inch.c. */
void fft_diag_retina4inch_install(uintptr_t base);
#endif

#ifdef FFT_DIAG_TGAICON
/* #882 probe: log geometry of active "iOSTgaIcon" promotional-icon slots
 * drawn in Main_FrameRender's 12-slot loop. See dat_diag_tgaicon.c. */
void fft_diag_tgaicon_install(uintptr_t base);
#endif

#ifdef FFT_DIAG_TEXBIND
/* #882 probe: log each distinct GL texture id bound at CEGL2_IF::DrawPacket's
 * glBindTexture call site while flushing queued 2D UI sprites. See
 * dat_diag_texturebind.c. */
void fft_diag_texturebind_install(uintptr_t base);
#endif

#ifdef FFT_DIAG_SETTINGSICON2
/* #882 probe: log the sprite-array slot index (DAT_019ec814), resulting
 * sprite pointer and x,y position at the single AddSprite call inside
 * FUN_002d0b28, the function that actually draws CRECT 0x29/0x2a's icon.
 * See dat_diag_settingsicon2.c. */
void fft_diag_settingsicon2_install(uintptr_t base);
#endif

#endif
