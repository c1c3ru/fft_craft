/* T33 (primeiro passo, prova de splicing binário) -- reimplementação
 * pura de CSOUND_IF_SL::GetSLFormat(int channelCount), 0xbbc18 (20 B).
 * Ver docs/re-baseline/T33_GETSLFORMAT_SPLICE_POC.md e
 * docs/re-baseline/T33_SPLICE_POC_PRD.md.
 *
 * A convenção REAL do corpo original lê o argumento em r1, não em
 * r0 (confirmado por desmontagem dos 20 bytes reais, não suposto);
 * este arquivo usa a convenção C padrão (parâmetro em r0) porque é
 * o teste (docs/re-tools/test_t33_getslformat_splice_poc.py), não
 * esta função, que monta a ponte de um registrador pro outro no
 * scratch onde este código compilado é colado -- mantém esta
 * reimplementação limpa e independente da posição do call site
 * escolhido para a prova de conceito.
 */
int t33_getslformat_replacement(int channelCount) {
    if (channelCount == 1 || channelCount == 2) {
        return 0;
    }
    return -1;
}
