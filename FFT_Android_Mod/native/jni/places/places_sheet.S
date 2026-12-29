/* Folha de palavras do mapa em PT-BR (zlib), gerada por translation/tools/place_names.py. */
    .section .rodata
    .global fft_places_z, fft_places_z_end
    .hidden fft_places_z, fft_places_z_end
fft_places_z:
    .incbin "places/places_sheet.z"
fft_places_z_end:
    .section .note.GNU-stack, "", %progbits
