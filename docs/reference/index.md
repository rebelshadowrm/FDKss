# FDKss technical documentation

FDKss aims to provide [UE4SS](https://github.com/UE4SS-RE/RE-UE4SS)-comparable
modding utility for Falcom's Development Kit. UE4SS's
[documentation](https://docs.ue4ss.com/) is a reference for scripting, native mods,
inspection and SDK workflows. FDKss uses independently verified FDK equivalents;
UE4SS APIs, Unreal reflection and Blueprint assets are not interchangeable here.

- [Toolkit priorities and future consumer architecture](direction.md)
- [Supports: per-game capabilities and research targets](supports.md)
- [Installation and supported builds](installation.md)
- [Lua mod API](lua-api.md)
- [Combat observations and recording](combat-observations.md)
- [Objects, battle snapshots and resource observers](engine-api.md)
- [Copied application state on six non-Sky builds](application-state.md)
- [Copied Kyoto presentation rectangle](application-viewport.md)
- [Copied Scene class inventory](scene-inventory.md)
- [Copied stored Actor metadata](scene-actor-metadata.md)
- [Copied stored Actor spatial components](scene-actor-spatial.md)
- [Copied Nordics Actor names and raw flags](scene-actors.md)
- [Bounded saved Actor export summaries and comparisons](actor-export-summary.md)
- [Copied Nordics application timing](application-timing.md)
- [Copied Daybreak I, Daybreak II, Horizon and Kyoto Framework timing](framework-timing.md)
- [Copied stored scene identifiers in six non-Sky builds](current-scene.md)
- [Native C++ mods](native-mods.md)
- [Console, inspector, SDK and export tools](tools.md)
- [Save-driven Sky2 live integration](live-integration.md)
- [Shared autonomous tests, startup readiness and ownership limits](game-tests.md)
- [Offline structured gameplay acceptance](structured-gameplay-qa.md)
- [Feature-based release gates and representative mods](release-definition.md)
- [Source preview changelog](changelog.md)
- [TTD, ReClass.NET, BSim and Sky1 checksum assessment](integration-research.md)
- [Feature support and limitations](features.md)
- [Asset tools, upstream pins and fork decisions](asset-tools.md)
- [Runtime peers and external loader preflight](runtime-peers.md)
- [Offline archive, table and model workflows](offline-assets.md)

The guides describe implemented contracts. Supported means the specified pinned
build and bounded operation; it does not establish all game states or full parity.
For exact native declarations see [api.h](../../include/fdkss/api.h) and
[plugin.h](../../include/fdkss/plugin.h). Runnable examples are in
[examples](../../examples). Regression sources are in the repository's
[tests directory](https://github.com/rebelshadowrm/FDKss/tree/main/tests);
the [fixture policy](../../tests/fixtures/README.md) separates public and local
original-code checks.

See the [source preview publication audit](source-preview-audit.md) for build/test evidence and publication limits.

- [External stored-state reads without injection or owner-thread RPC](memory-state-trace.md)
- [Sample game process CPU time and memory](game-process-resources.md)
- [Summarize saved Windows crash metadata](minidump-summary.md)
