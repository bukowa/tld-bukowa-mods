using System.Collections;
using Il2CppTLD.Placement;
using MelonLoader;
using TestRunner;
using UnityEngine;

namespace ChaosLoot.Tests
{
    public sealed class FurnishSteps
    {
        private readonly TestContext context;
        private readonly Main mod = Melon<Main>.Instance;
        private readonly Dictionary<string, (string Name, Vector3 Position)> layout = new();

        public FurnishSteps(TestContext context) => this.context = context;

        [Step("I refurnish the house")]
        public IEnumerator Refurnish()
        {
            context.Note(mod.Furnisher.Furnish());
            for (int i = 0; i < 5; i++) yield return null;
            foreach (Furnisher.Piece piece in mod.Furnisher.Pieces)
                layout[piece.Item.GetComponent<Placeable>().m_Guid] = (piece.Item.name, piece.Item.transform.position);
        }

        [Step("at least (\\d+)% of the furniture stands somewhere else")]
        public void Different(int percent)
        {
            int count = mod.Furnisher.Pieces.Count;
            int moved = mod.Furnisher.Pieces.Count(p => Vector3.Distance(p.Start, p.Item.transform.position) > 0.5f);
            Check.That(count > 0 && moved * 100 >= count * percent, $"{moved} of {count}");
        }

        [Step("every room and exit can be reached")]
        public void Reachable()
        {
            string problem = mod.Furnisher.Paths.FindProblem();
            Check.That(problem == null, problem);
        }

        [Step("the furniture stands where I left it")]
        public void Kept()
        {
            var wrong = new List<string>();
            var now = new Dictionary<string, Placeable>();
            foreach (Placeable placeable in UnityEngine.Object.FindObjectsOfType<Placeable>())
                if (!string.IsNullOrEmpty(placeable.m_Guid)) now[placeable.m_Guid] = placeable;
            foreach (var (guid, (name, position)) in layout)
            {
                if (!now.TryGetValue(guid, out Placeable piece)) wrong.Add($"{name} is missing");
                else if (Vector3.Distance(piece.transform.position, position) is var distance and > 0.05f)
                    wrong.Add($"{name} is {distance:0.0} m away");
            }
            foreach (string line in wrong.Take(8)) context.Note(line);
            Check.That(wrong.Count == 0, $"{wrong.Count} of {layout.Count} pieces");
        }
    }
}
