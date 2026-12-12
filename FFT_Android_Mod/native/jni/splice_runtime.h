/* T33 (4o passo): mecanismo generico de splicing num processo real
 * (nao Unicorn) -- ver docs/re-baseline/T33_SHIM_SPLICE_INTEGRATION_PRD.md.
 * Arquitetura-independente na assinatura; a codificacao do `bl` em
 * fft_splice_patch_bl e especifica de ARM32 (unica ABI onde isto e
 * usado de verdade); noutra arquitetura a funcao falha explicitamente
 * (retorno != 0), nunca escreve bytes errados. */
#ifndef FFT_SPLICE_RUNTIME_H
#define FFT_SPLICE_RUNTIME_H

#include <stdint.h>

/* Le os 4 bytes em at_addr e confirma que codificam exatamente o
 * `bl` ARM esperado para expected_target_addr (mesma aritmetica
 * ja validada em docs/re-tools/test_t33_getslformat_splice_poc.py).
 * Retorna 1 se bater, 0 se nao bater OU se expected_target_addr
 * estiver fora do alcance de 24 bits assinados do `bl` (nunca
 * considera uma leitura fora de alcance como "bateu"). */
int fft_splice_bytes_match_expected_bl(uintptr_t at_addr, uintptr_t expected_target_addr);

/* Sobrescreve os 4 bytes em at_addr com um `bl` ARM pra new_target_addr.
 * So escreve se fft_splice_bytes_match_expected_bl(at_addr, original_target_addr)
 * for verdadeiro primeiro -- nunca patcha sem confirmar o estado atual.
 * Faz mprotect(RW) na pagina, escreve, mprotect de volta pro valor
 * original de protecao, e limpa o cache de instrucao ARM (necessario:
 * I-cache e D-cache sao separados em ARM, escrever memoria nao basta
 * pra CPU ver o codigo novo). Retorna 0 em sucesso, -1 em qualquer
 * falha (bytes atuais nao batem, alcance do bl insuficiente, mprotect
 * falhou) -- nunca aborta o processo: quem chama decide se segue
 * delegando 100% pro original. */
int fft_splice_patch_bl(uintptr_t at_addr, uintptr_t original_target_addr,
                         uintptr_t new_target_addr);

/* Resolve o endereco base de carregamento (ASLR) da biblioteca
 * compartilhada que contem known_symbol_addr, via dladdr(). Retorna
 * 0 (base desconhecida) se dladdr falhar -- nunca inventa um valor. */
uintptr_t fft_splice_resolve_image_base(const void *known_symbol_addr);

#endif /* FFT_SPLICE_RUNTIME_H */
