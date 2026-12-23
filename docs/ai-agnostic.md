# AI-agnostic design (rascunho interno)

## Princípio
Skills escritas uma vez, no formato aberto Agent Skills (pasta + SKILL.md com
frontmatter name/description), sem comandos exclusivos de nenhuma ferramenta.
Rodam em Claude Code, Kiro, GitHub Copilot, Codex, Cursor, Gemini CLI etc.

## Regras para manter agnóstico
- Nada de sintaxe específica (ex.: steering files do Kiro, hooks do Claude)
  dentro da skill; adaptadores ficam em pastas separadas, opcionais.
- Descrever o "o quê" e o "por quê"; deixar o "como executar" para o agente
  descobrir no repo (build file, CI, convenções do projeto).
- Exemplos neutros: comandos padrão (mvn, gradle, npm) só como ilustração.
- Evidência sempre: saída real de comando, nunca número inventado — vale
  para qualquer agente.

## Mutation testing por linguagem (a skill escolhe a ferramenta)
| Ecossistema | Ferramenta |
|---|---|
| Java / JVM (Kotlin, Scala, Groovy) | PIT (pitest) |
| JavaScript / TypeScript | Stryker |
| C# / .NET | Stryker.NET |
| Scala | Stryker4s |
| Python | mutmut |
| Go | go-mutesting / gremlins |
| Rust | cargo-mutants |
| PHP | Infection |
| C / C++ | Mull |

PIT é JVM — é a sua realidade hoje (Java), mas a skill de mutação do repo
deve ser sobre o método (escopo, triagem, mutantes manuais), não sobre o PIT.
