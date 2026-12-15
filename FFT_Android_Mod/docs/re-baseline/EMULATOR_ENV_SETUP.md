# Ambiente de emulador Android (AVD fft30) — setup e limites

Registro de 2026-12-15. Tudo abaixo foi executado nesta sessão; o que não foi executado está marcado.

## Setup (confirmado)

| Item | Valor |
|---|---|
| Host | 8 núcleos, 14 GB RAM, `/dev/kvm` acessível |
| SDK | `/var/tmp/fft-emu/Sdk` (disco raiz; `/home` estava com <6 GB livres). `~/Android/Sdk` e `~/.android/avd` são links simbólicos para `/var/tmp/fft-emu/` |
| Pacotes | `cmdline-tools`, `emulator`, `platform-tools`, `system-images;android-30;google_apis;x86_64` |
| AVD | `fft30`: Android 11 x86_64, 4 GB RAM, 4 núcleos, dados 2 GB, `libndk_translation` (ARM→x86) |
| Boot | `emulator -avd fft30 -no-window -no-audio -no-snapshot -gpu swiftshader_indirect -accel on` (~61 s) |
| APK | `FFT_Android_Mod/build/FFT_Android_Mod-signed.apk` sha256 `e0d61df4d2e91c3e963ece74eb36abf509389b8c2bd801271a0e7f0659e64659` |
| Instalação | `adb install --abi armeabi ...` (sem `--abi`, o emulador escolhe `lib/x86`; com `armeabi-v7a` falha com `INSTALL_FAILED_NO_MATCHING_ABIS`) |
| ELF ARM | `lib/armeabi/libgl2jni.so` sha256 `bf913415ab9458a83b14ac8c8a0fa3430d1f5d18bfbcd7c7472d6f5e8b4850bc` |
| OBB | `main.202000.com.square_enix.android_googleplay.FFT_en2.obb` (815.622.218 B) em `/sdcard/Android/obb/<pkg>/`, após `adb root`; é preciso `chown media_rw:ext_obb_rw` e contexto SELinux `media_rw_data_file` (detalhes em `EMULATOR_REPRO_738_743.md`) |

Armadilhas encontradas: `pkill -f "emulator.*fft30"` mata o próprio shell que contém o padrão; o `/home` (`/dev/sda1`) enche durante a instalação da imagem, por isso o SDK ficou em `/var/tmp`.

## Limites (o que o emulador NÃO prova)

- Roda tradução ARM→x86 e GPU swiftshader; o Xiaomi M2101K7BI é ARM32 nativo. Divergências podem vir do tradutor.
- Não substitui as validações em dispositivo físico: #725, #726, #727, #728 e #732 continuam abertas.
- Um único emulador: apenas um agente/processo deve usá-lo por vez.

## Resultados desta sessão (nenhuma issue fechada)

| Issue | Estado | Evidência |
|---|---|---|
| #738 | parcialmente reproduzido; causa `m_iMode` **não provada** | PR #755, `EMULATOR_REPRO_738_743.md` |
| #743 | não reproduzível (jogo morre antes de New Game) | PR #755 |
| #702 | slot `0x34615c` = `load_base + 0x19dd0d0` (`g_FFTState`) **confirmado**; estado de jogo que decide o BL `0x2bf008` **pendente** | PR #754, `R01_SOUND_SLOT_RUNTIME.md` |

Próximos experimentos (hipóteses, não resultados): gdb/gdbserver com breakpoint em `exit` para #738; ler `/proc/<pid>/maps` e `*(base+0x34615c)` no AVD para refutar/confirmar o delta de #702.

## Não executado

Teste em aparelho físico; suíte completa de 528 testes e CI; fluxo New Game/Ramza; simbolização de endereços traduzidos.
