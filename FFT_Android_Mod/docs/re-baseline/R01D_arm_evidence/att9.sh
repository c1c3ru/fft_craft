#!/system/bin/sh
# R01D att9: auto-attach; ajustes TEMPORARIOS de registrador (sem alterar bytes do ELF/APK):
#  - r3+=0x10 em 0xb6244 (janela do inflate, ja documentado no R01C)
#  - EXPERIMENTO H5: no modo Main (thread 0x2b5eb4) emular o -15 do adaptador de catalogo:
#      0x2b5f08 (CFILE_DAT::Load)  r1-=15 r2-=15 ; 0x2b5f7c (CFILE_DAT::Decode) r1-=15
M="19db20c,19dd1a8,19dcca4,34615c"
exec /data/local/tmp/bptrace2 auto 0 "*fix_r3:b6244,+3.10" "*mode1824:2b1824,$M" "*h3res59d0:2b59d0" "exitcall:2b19a0,$M" "*ldr2_entry:2b5eb4" "*load2:2b5f08,+1.-f,+2.-f" "*dec_call:2b5f7c,+1.-f" "*dec_ret:2b5f80" "*img_a2240:a2240,@2,#2.40" "*img_ret:ada68" "*ada14ret:2b5f50" "thr2_fail:2b5f90" "thr2_ok:2b5fa4" "*main_sync_ret:2bbbf8" "*fn2b2b7c:2b2b7c,$M" "blsite:2b2bac" "*chkSeDouble:2bf008,$M" > /data/local/tmp/bpt.log 2>&1
