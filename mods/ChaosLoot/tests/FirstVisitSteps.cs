using Il2Cpp;
using MelonLoader;
using TestRunner;

namespace ChaosLoot.Tests
{
    public sealed class FirstVisitSteps : IDisposable
    {
        private readonly TestContext context;
        private readonly Main mod = Melon<Main>.Instance;

        public FirstVisitSteps(TestContext context) => this.context = context;

        public void Dispose() => mod.FirstVisit.EnabledInTest = false;

        [Step("buildings change by themselves")]
        public void Enable() => mod.FirstVisit.EnabledInTest = true;

        [Step("I have never been to \"(.+)\"")]
        public void Forget(string house)
        {
            if (GameManager.m_ActiveScene == house) throw new InvalidOperationException("already there");
            foreach (string name in new[] { SaveGameSystem.GetCurrentSaveName(), SaveGameSlots.AUTOSAVE_SLOT_NAME })
            {
                SaveGameSlots.GetSaveSlotFromName(name)?.m_Dict.Remove(house);
                if (SaveGameSlots.HasFilenameInSlot(name, house)) throw new InvalidOperationException($"{name} still remembers {house}");
            }
        }

        [Step("the house has changed by itself")]
        public void Changed()
        {
            Check.That(mod.FirstVisit.LastChanged == GameManager.m_ActiveScene, $"last changed: {mod.FirstVisit.LastChanged ?? "nothing"}");
            Check.That(mod.Furnisher.Pieces.Count > 0 && mod.Scatterer.Moves.Count > 0,
                $"{mod.Furnisher.Pieces.Count} pieces, {mod.Scatterer.Moves.Count} items");
            context.Note($"{mod.Furnisher.Pieces.Count} pieces of furniture, {mod.Scatterer.Moves.Count} items");
        }

        [Step("I remember how it looks")]
        public void Remember() => context.State["look"] = Look();

        [Step("it looks as I remember it")]
        public void Same()
        {
            string[] expected = context.State["look"].Split('\n'), now = Look().Split('\n');
            List<string> missing = expected.Except(now).ToList();
            foreach (string line in missing.Take(8)) context.Note($"not there any more: {line}");
            Check.That(missing.Count == 0, $"{missing.Count} of {expected.Length}");
        }

        private static string Look()
        {
            var lines = new List<string>();
            foreach (DecorationItem item in UnityEngine.Object.FindObjectsOfType<DecorationItem>())
                // The game itself moves a picture when it loads FarmHouseA.
                if (!item.name.Contains("PictureFrame")) lines.Add(Line(item.name, item.transform.position));
            foreach (GearItem item in Scatterer.FindLooseItems()) lines.Add(Line(item.name, item.transform.position));
            return string.Join("\n", lines.OrderBy(l => l));
        }

        /// Without endings like " (3)": the game drops them from items.
        private static string Line(string name, UnityEngine.Vector3 p)
            => FormattableString.Invariant($"{name.Split(" (")[0]} {p.x:0.0} {p.y + 100:0.0} {p.z:0.0}").Replace("-0.0", "0.0");
    }
}
