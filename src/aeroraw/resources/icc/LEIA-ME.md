# Perfis ICC incorporados

Origem: projeto **Compact ICC Profiles** (Clinton Ingram), https://github.com/saucecontrol/Compact-ICC-Profiles
Licença: **CC0 1.0 Universal** (domínio público), verificada pela API do GitHub em 2026-12-07.

| Arquivo | Descrição interna | Versão ICC | Curva (rTRC, `para` tipo 3: g, a, b, c, d) | SHA-256 |
|---|---|---|---|---|
| sRGB-v4.icc | sRGB | 4.2 | 2.40004, 0.94786, 0.05214, 0.07739, 0.04045 | c56e1685d888f5edb92fe07f2750f387f8fe8e91b32ff8fb0b56bfbbb9458353 |
| AdobeCompat-v4.icc | A98C (compatível com Adobe RGB 1998) | 4.2 | 2.19999695, 1, 0, 0.03125, 0.05567932 | 1e35b53d118eba6835a7bac06137ea87cd5ad6eee97b20a88b29ab6356b00e43 |
| ProPhoto-v4.icc | ROMM (ProPhoto RGB) | 4.2 | 1.80000305, 1, 0, 0.0625, 0.03125 | 090daf740c136b4a63bf979d64f034b4a65aa5abbb04a0917729222afe2bb5c2 |

Regra do projeto: a curva de transferência aplicada aos pixels é **derivada dos parâmetros
deste perfil** (ver DECISIONS.md, D-07), garantindo que pixels e perfil sejam coerentes.
"Adobe RGB" é marca registrada da Adobe; por isso o perfil se chama "AdobeCompat"/"A98C".
