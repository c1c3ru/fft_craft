/* Cópia deliberadamente quebrada de t33_getslformat_replacement.c,
 * usada só pelo teste de fault injection em
 * docs/re-tools/test_t33_getslformat_splice_poc.py: confirma que o
 * splice do call site real está genuinamente ativo (uma divergência
 * aqui tem que aparecer no `.so` patchado), não um no-op silencioso.
 * Única mudança: aceita channelCount==3 como válido também.
 */
int t33_getslformat_replacement_faulty(int channelCount) {
    if (channelCount == 1 || channelCount == 2 || channelCount == 3) {
        return 0;
    }
    return -1;
}
