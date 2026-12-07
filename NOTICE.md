# Ownership and third-party notices

The root MIT license applies to independently authored FDKss code, examples,
portable guidance and skills. It does not relicense third-party materials, game
software or upstream sources invoked externally.

- Lua 5.4.8: MIT; fetched at a pinned source hash, with its license/header installed
  under licenses/.
- The Lua JSON decoder uses yyjson 0.13.0 (MIT). The distribution includes
  `licenses/yyjson-license.txt`. [Upstream source](https://github.com/ibireme/yyjson/tree/0.13.0)
- MinHook 1.3.4: BSD-2-Clause; Dear ImGui 1.92.9b: MIT. Pinned downloads retain
  upstream notices in installed licenses/.
- FalcomSchema/KuroTools metadata: MIT; notices accompany unchanged metadata and
  the maintained correction patch under tools/schemas/.
- PH3 P3A format reference: MIT notice under tools/licenses/.

Other peers remain external/research references under their terms. GPL model
source/data, ED9 noncommercial source, unlicensed SoraSaveSlots/Ingert/FPACker
sources and their binaries are not incorporated. See tools/peer_resources.json
and the [register](docs/reference/asset-tools.md).

Public source retains bounded signatures, layout annotations and restoration
fingerprints needed for supported-build interoperability. These identify original
game contracts; FDKss claims no ownership of Falcom software and grants no game
rights. Game executables, archives, saves, raw traces and bulky original-byte
research fixtures are excluded from the published tree and history. Synthetic
fixtures and generated numerical comparisons are identified separately.

FDKss is independent and experimental, not affiliated with or endorsed by Falcom,
publishers, PH3 or UE4SS. Referenced names belong to their respective owners.
