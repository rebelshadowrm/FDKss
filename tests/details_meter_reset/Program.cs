using System.Text.Json;
using Sora2.Details.Core;

// Exercise the peer's unchanged replay loader and meter implementation.
var includeMoves = args.Length == 2 && args[1] == "--moves";
var includeRecaps = args.Length == 2 && args[1] == "--recaps";
var includeResources = args.Length == 2 && args[1] == "--resources";
var includeDamageAmounts = args.Length == 2 && args[1] == "--damage-amounts";
var includeHpLoss = args.Length == 2 && args[1] == "--hp-loss";
var includeOutcomes = args.Length == 2 && args[1] == "--action-outcomes";
var includeStatuses = args.Length == 2 && args[1] == "--statuses";
var includeTriggers = args.Length == 2 && args[1] == "--action-triggers";
var includeCombatants = args.Length == 2 && args[1] == "--combatants";
var includePhases = args.Length == 2 && args[1] == "--combat-phases";
var hasProjection = includeMoves || includeRecaps || includeResources || includeDamageAmounts || includeHpLoss || includeOutcomes || includeStatuses || includeTriggers || includeCombatants || includePhases;
var encounters = EncounterReplay.Load(hasProjection ? args[0] : args.Single());
if (includePhases)
{
    Console.WriteLine(JsonSerializer.Serialize(encounters.Select(encounter => new
    {
        id = encounter.Id,
        phases = EncounterProjection.FullTimeline(encounter)
            .Where(row => row.Kind == CombatEventKind.ActionObserved &&
                row.EventStage?.StartsWith("combat-phase-", StringComparison.Ordinal) == true)
            .Select(row => new { row.Sequence, row.EventStage, row.RawEffectId, row.ActionId, row.SourceId, row.TargetId, row.EffectiveAmount })
    })));
    return;
}
if (includeCombatants)
{
    Console.WriteLine(JsonSerializer.Serialize(encounters.Select(encounter => new
    {
        id = encounter.Id,
        actors = encounter.Actors.Select(actor => new { actor.Id, actor.Name, team = actor.Team.ToString() }),
        transitions = EncounterProjection.FullTimeline(encounter)
            .Where(row => row.Kind == CombatEventKind.ActionObserved &&
                row.EventStage?.StartsWith("combatant-", StringComparison.Ordinal) == true)
            .Select(row => new { row.Sequence, row.TargetId, row.EventStage, row.SourceId, row.EffectiveAmount })
    })));
    return;
}
if (includeTriggers)
{
    Console.WriteLine(JsonSerializer.Serialize(encounters.Select(encounter => new
    {
        id = encounter.Id,
        triggers = EncounterProjection.FullTimeline(encounter)
            .Where(row => row.Kind == CombatEventKind.ActionObserved &&
                row.EventStage?.StartsWith("action-trigger-", StringComparison.Ordinal) == true)
            .Select(row => new
            {
                row.ActionId, row.SourceId, row.TargetId, row.MoveId, row.MoveName, row.RawEffectId,
                row.EventStage, row.EffectiveAmount
            })
    })));
    return;
}
if (includeStatuses)
{
    Console.WriteLine(JsonSerializer.Serialize(encounters.Select(encounter => new
    {
        id = encounter.Id,
        statuses = EncounterProjection.FullTimeline(encounter).Where(row => row.Kind == CombatEventKind.Status)
            .Select(row => new
            {
                row.Sequence, row.TargetId, row.SourceId, row.ActionId, row.MoveId, row.RawEffectCode, row.RawEffectId,
                row.EventStage, row.HpBefore, row.HpAfter, row.EffectiveAmount
            })
    })));
    return;
}
if (includeOutcomes)
{
    Console.WriteLine(JsonSerializer.Serialize(encounters.Select(encounter => new
    {
        id = encounter.Id,
        outcomes = EncounterProjection.FullTimeline(encounter)
            .Where(row => row.Kind == CombatEventKind.ActionObserved &&
                row.EventStage?.StartsWith("action-outcome-", StringComparison.Ordinal) == true)
            .Select(row => new
            {
                row.Sequence, row.TargetId, row.SourceId, row.ActionId, row.MoveId, row.RawEffectId,
                row.EventStage, row.HpBefore, row.HpAfter, row.EffectiveAmount, row.ResolvedAmount
            })
    })));
    return;
}
if (includeHpLoss)
{
    Console.WriteLine(JsonSerializer.Serialize(encounters.Select(encounter => new
    {
        id = encounter.Id,
        losses = EncounterProjection.FullTimeline(encounter).Where(row => row.Kind == CombatEventKind.HpLoss)
            .Select(row => new
            {
                row.Sequence, row.TargetId, row.SourceId, row.ActionId, row.MoveId, row.RawEffectId,
                row.HpBefore, row.HpAfter, row.EffectiveAmount, row.ResolvedAmount
            })
    })));
    return;
}
if (includeDamageAmounts)
{
    Console.WriteLine(JsonSerializer.Serialize(encounters.Select(encounter => new
    {
        id = encounter.Id,
        hits = EncounterProjection.FullTimeline(encounter).Where(row => row.Kind == CombatEventKind.Damage)
            .Select(row => new { row.Sequence, row.ActionId, row.RawEffectId, row.SourceId, row.TargetId, row.IsCritical, amounts = DamageAmounts.From(row) })
    })));
    return;
}
if (includeResources)
{
    Console.WriteLine(JsonSerializer.Serialize(encounters.Select(encounter => new
    {
        id = encounter.Id,
        resources = EncounterProjection.FullTimeline(encounter).Where(row => row.Kind == CombatEventKind.ResourceChange)
            .Select(row => new
            {
                row.Sequence, row.ActionId, row.SourceId, row.TargetId, row.MoveId, row.RawEffectId,
                row.Resource, row.ResourceBefore, row.ResourceObservedAfter, row.EffectiveAmount
            })
    })));
    return;
}
if (includeRecaps)
{
    Console.WriteLine(JsonSerializer.Serialize(encounters.Select(encounter => new
    {
        id = encounter.Id,
        deaths = EncounterProjection.Rows(encounter, MeterMode.Deaths).Select(row => new { row.Key, row.Value }),
        recaps = encounter.Events.Where(row => row.Kind == CombatEventKind.Knockout).Select(knockout => new
        {
            knockout.Sequence,
            knockout.TargetId,
            timeline = EncounterProjection.DeathRecap(encounter, knockout.Sequence).Select(row => new
            {
                row.Sequence, row.ActionId, row.SourceId, row.TargetId, row.MoveName,
                kind = row.Kind.ToString(), row.EffectiveAmount
            })
        })
    })));
    return;
}
if (includeMoves)
{
    Console.WriteLine(JsonSerializer.Serialize(encounters.Select(encounter => new
    {
        id = encounter.Id,
        moves = Enum.GetValues<MeterMode>().ToDictionary(mode => mode.ToString(), mode =>
            EncounterProjection.Rows(encounter, mode).ToDictionary(row => row.Key, row =>
                EncounterProjection.MoveGroups(encounter, mode, row.Key).Select(group => new
                {
                    group.Key, group.Name, group.Value, damageClass = group.DamageClass.ToString(),
                    hits = group.Hits.Select(hit => new
                    {
                        hit.Sequence, hit.ActionId, hit.MoveId, hit.MoveName, hit.MoveNameProvenance, hit.DamageClassProvenance
                    }).ToArray()
                }).ToArray()))
    })));
    return;
}
Console.WriteLine(JsonSerializer.Serialize(encounters.Select(encounter => new
{
    id = encounter.Id,
    label = encounter.Label,
    enemies = encounter.Actors.Where(actor => actor.Team == CombatTeam.Enemy).Select(actor => actor.Name),
    meters = Enum.GetValues<MeterMode>().ToDictionary(mode => mode.ToString(), mode =>
        EncounterProjection.Rows(encounter, mode).Select(row => new { row.Key, row.Name, row.Value }).ToArray())
})));
