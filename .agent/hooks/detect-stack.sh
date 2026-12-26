#!/usr/bin/env bash
# detect-stack.sh — deteta a stack de um repo e o comando de testes.
# Parte do padrão "Infraestrutura Agêntica Governada" (GOVERNED-AGENT.md).
#
# Uso:
#   source detect-stack.sh
#   detect_stack [ROOT]          # define STACK, TEST_CMD, TEST_FILES
#   detect_stack --format=github-output [ROOT]   # imprime stack=... / test_cmd=... (para CI)
#
# Variáveis definidas:
#   STACK      — dart | python | node | dotnet | go | php | generic
#   TEST_CMD   — comando de testes (vazio se generic/sem testes)
#   TEST_FILES — glob aproximado de ficheiros de teste (para contagem)
#   STACK_REASON — sinal que determinou a stack
#
# Regras: nunca falha por falta de runner; apenas reporta. A deteção usa
# ficheiros marcadores do repo; a ordem abaixo é a prioridade.
set -u

GOVERNED_DETECT_VERSION="1.0.0"

detect_stack() {
    local fmt=""
    local root="."
    for arg in "$@"; do
        case "$arg" in
            --format=github-output) fmt="github-output" ;;
            *) root="$arg" ;;
        esac
    done

    STACK="generic"
    TEST_CMD=""
    TEST_FILES=""
    STACK_REASON="nenhum marcador de stack encontrado"

    if [ -f "$root/pubspec.yaml" ]; then
        STACK="dart"
        if grep -qi "flutter" "$root/pubspec.yaml" 2>/dev/null; then
            TEST_CMD="flutter test"
            STACK_REASON="pubspec.yaml (flutter)"
        else
            TEST_CMD="dart test"
            STACK_REASON="pubspec.yaml (dart)"
        fi
        TEST_FILES="test/*_test.dart"
    elif [ -d "$root/test" ] && ls "$root"/test/*_test.dart >/dev/null 2>&1; then
        # Clone parcial Flutter (ex.: só lib/ + test/ sem pubspec.yaml)
        STACK="dart"
        TEST_CMD="flutter test"
        STACK_REASON="test/*_test.dart"
        TEST_FILES="test/*_test.dart"
    elif [ -f "$root/pytest.ini" ] || [ -f "$root/pyproject.toml" ] || [ -f "$root/setup.py" ] || [ -f "$root/requirements.txt" ]; then
        STACK="python"
        TEST_CMD="python -m pytest -q"
        STACK_REASON="marcador python (pytest.ini/pyproject/setup/requirements)"
        TEST_FILES="test_*.py *_test.py tests/"
    elif [ -d "$root/tests" ] && ls "$root"/tests/*.py >/dev/null 2>&1; then
        STACK="python"
        TEST_CMD="python -m pytest -q"
        STACK_REASON="tests/*.py"
        TEST_FILES="test_*.py *_test.py tests/"
    elif [ -f "$root/package.json" ]; then
        STACK="node"
        if [ -f "$root/pnpm-lock.yaml" ]; then
            TEST_CMD="pnpm test"
        elif [ -f "$root/yarn.lock" ]; then
            TEST_CMD="yarn test"
        else
            TEST_CMD="npm test"
        fi
        STACK_REASON="package.json"
        TEST_FILES="*.test.ts *.spec.ts *.test.js *.spec.js __tests__/"
    elif ls "$root"/*.sln "$root"/*.csproj >/dev/null 2>&1; then
        STACK="dotnet"
        TEST_CMD="dotnet test"
        STACK_REASON="*.sln/*.csproj"
        TEST_FILES="*Test.cs *Tests/"
    elif [ -f "$root/go.mod" ]; then
        STACK="go"
        TEST_CMD="go test ./..."
        STACK_REASON="go.mod"
        TEST_FILES="*_test.go"
    elif [ -f "$root/composer.json" ]; then
        STACK="php"
        if [ -x "$root/vendor/bin/phpunit" ]; then
            TEST_CMD="vendor/bin/phpunit"
        else
            TEST_CMD="phpunit"
        fi
        STACK_REASON="composer.json"
        TEST_FILES="tests/ *Test.php"
    fi

    if [ "$fmt" = "github-output" ]; then
        {
            echo "stack=$STACK"
            echo "test_cmd=$TEST_CMD"
            echo "stack_reason=$STACK_REASON"
        }
        return 0
    fi
    return 0
}

# Se executado diretamente (não sourced), imprime a deteção.
if [ "${BASH_SOURCE[0]}" = "$0" ]; then
    detect_stack "$@"
    printf 'stack=%s\ntest_cmd=%s\nreason=%s\n' "$STACK" "$TEST_CMD" "$STACK_REASON"
fi
