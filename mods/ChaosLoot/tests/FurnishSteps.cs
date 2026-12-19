using System.Collections;
using System.Text.Json;
using Il2Cpp;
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

        private sealed record Place(string Name, float X, float Y, float Z);

        public FurnishSteps(TestContext context) => this.context = context;

        [Step("I refurnish the house")]
        public IEnumerator Refurnish()
        {
            context.Note(mod.Furnisher.Furnish());
            for (int i = 0; i < 5; i++) yield return null;
            var layout = new Dictionary<string, Place>();
            foreach (Furnisher.Piece piece in mod.Furnisher.Pieces)
            {
                Vector3 position = piece.Item.transform.position;
                layout[piece.Item.GetComponent<Placeable>().m_Guid] = new Place(piece.Item.name, position.x, position.y, position.z);
            }
            context.State["layout"] = JsonSerializer.Serialize(layout);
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

        [Step("no furniture is invisible")]
        public void Visible()
        {
            var invisible = new List<string>();
            int count = 0;
            foreach (DecorationItem item in UnityEngine.Object.FindObjectsOfType<DecorationItem>())
            {
                var renderers = item.GetComponentsInChildren<Renderer>();
                if (renderers.Count == 0) continue;
                count++;
                if (!renderers.Any(r => r.enabled)) invisible.Add(item.name);
            }
            foreach (string name in invisible.Take(8)) context.Note(name);
            Check.That(count > 0 && invisible.Count == 0, $"{invisible.Count} of {count}");
        }

        [Step("the furniture stands where I left it")]
        public void Kept()
        {
            var layout = JsonSerializer.Deserialize<Dictionary<string, Place>>(context.State["layout"]);
            var wrong = new List<string>();
            var now = new Dictionary<string, Placeable>();
            foreach (Placeable placeable in UnityEngine.Object.FindObjectsOfType<Placeable>())
                if (!string.IsNullOrEmpty(placeable.m_Guid)) now[placeable.m_Guid] = placeable;
            foreach (var (guid, (name, x, y, z)) in layout)
            {
                var position = new Vector3(x, y, z);
                if (!now.TryGetValue(guid, out Placeable piece)) wrong.Add($"{name} is missing");
                else if (Vector3.Distance(piece.transform.position, position) is var distance and > 0.05f)
                    wrong.Add($"{name} is {distance:0.0} m away");
            }
            foreach (string line in wrong.Take(8)) context.Note(line);
            Check.That(wrong.Count == 0, $"{wrong.Count} of {layout.Count} pieces");
        }
    }
}
