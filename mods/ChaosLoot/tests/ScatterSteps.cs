using System.Collections;
using Il2Cpp;
using MelonLoader;
using TestRunner;
using UnityEngine;

namespace ChaosLoot.Tests
{
    public sealed class ScatterSteps : IDisposable
    {
        private const float PlaceTolerance = 0.05f;

        private readonly TestContext context;
        private readonly Main mod = Melon<Main>.Instance;
        private readonly List<string> hanging = new(), stuck = new(), unreachable = new();
        private readonly Dictionary<string, int> itemsOnPiece = new();
        private readonly List<(string Name, Vector3 Position)> before = new(), after = new();
        private int moved, total, problemPictures;

        public ScatterSteps(TestContext context) => this.context = context;

        public void Dispose() => mod.Scatterer.Undo();

        [Step("I (?:am in|go to) \"(.+)\"")]
        public IEnumerator GoTo(string house)
        {
            if (GameManager.m_ActiveScene == house) yield break;
            while (!mod.Teleport.CanGo) yield return null;
            mod.Teleport.GoTo(house);
            while (mod.Teleport.IsBusy) yield return null;
            for (int i = 0; i < 60; i++) yield return null;
            if (GameManager.m_ActiveScene != house) throw new InvalidOperationException($"still in {GameManager.m_ActiveScene}");
        }

        [Step("I scatter the items")]
        public IEnumerator ScatterOnce() => Scatter(1);

        [Step("I scatter the items (\\d+) times")]
        public IEnumerator Scatter(int times)
        {
            for (int i = 0; i < times; i++)
            {
                // Every round starts from the original places, like a new game.
                if (i > 0) mod.Scatterer.Undo();
                before.Clear();
                before.AddRange(LooseItems());
                mod.Scatterer.Scatter();
                yield return null;
                yield return null;
                Inspect();
            }
            after.Clear();
            foreach (Scatterer.Move move in mod.Scatterer.Moves) after.Add((move.Item.name, move.Item.transform.position));
            if (total == 0) throw new InvalidOperationException("there was nothing to scatter");
            context.Note($"{moved} of {total} items moved, {itemsOnPiece.Values.Sum()} onto {itemsOnPiece.Count} pieces of furniture");
        }

        [Step("I undo the scattering")]
        public void Undo() => mod.Scatterer.Undo();

        [Step("at least (\\d+)% of the items found a new place")]
        public void FoundPlace(int percent)
            => Check.That(moved * 100 >= total * percent, $"only {moved} of {total}");

        [Step("nothing hangs in the air")]
        public void NothingHangs() => CheckNone(hanging, moved);

        [Step("nothing is stuck inside something else")]
        public void NothingStuck() => CheckNone(stuck, moved);

        [Step("the player can see and reach every item")]
        public void AllReachable() => CheckNone(unreachable, moved);

        [Step("no piece of furniture holds more than (\\d+)% of the items on furniture")]
        public void FairFurniture(int percent)
        {
            int sum = itemsOnPiece.Values.Sum();
            Check.That(sum > 0, "nothing is on furniture");
            var ordered = itemsOnPiece.OrderByDescending(p => p.Value).ToList();
            foreach (var (piece, count) in ordered.Take(5)) context.Note($"{count * 100 / sum,3}%  {piece}");
            Check.That(ordered[0].Value * 100 <= sum * percent, $"'{ordered[0].Key}' has {ordered[0].Value} of {sum}");
        }

        [Step("every scattered item is where it was put")]
        public void StillThere() => CheckPlaces(after);

        [Step("every item is back in its original place")]
        public void BackAgain() => CheckPlaces(before);

        [Step("I take pictures of the fullest furniture")]
        public IEnumerator TakePictures()
        {
            var groups = mod.Scatterer.Moves.Where(m => m.Piece != null).GroupBy(m => m.Piece)
                .OrderByDescending(g => g.Count()).Take(4).ToList();
            for (int i = 0; i < groups.Count; i++)
            {
                Vector3 target = BoundsOf(groups[i].First().Item).center;
                if (!Space3D.TryFindView(target, out Vector3 eye)) continue;
                string file = $"{GameManager.m_ActiveScene}-{i + 1}.png";
                Photo.Take(Path.Combine(context.OutputDirectory, file), eye, target);
                context.Note($"{file}: {groups[i].Key.Name}");
                yield return null;
            }
        }

        private void Inspect()
        {
            moved += mod.Scatterer.Moves.Count;
            total += before.Count;
            foreach (Scatterer.Move move in mod.Scatterer.Moves)
            {
                string where = $"{move.Item.name} at {Format(move.Item.transform.position)} on {move.Piece?.Name ?? "floor"}";
                if (move.Piece != null)
                    itemsOnPiece[move.Piece.Label] = itemsOnPiece.GetValueOrDefault(move.Piece.Label) + 1;
                if (!Rests(move.Item)) hanging.Add(where);
                if (FindPenetration(move.Item) is string other)
                {
                    stuck.Add($"{where}, inside {other}");
                    PhotographProblem(move.Item);
                }
                if (!Space3D.TryFindView(BoundsOf(move.Item).center, out _)) unreachable.Add(where);
            }
        }

        private void PhotographProblem(GearItem item)
        {
            if (problemPictures >= 5) return;
            Vector3 target = BoundsOf(item).center;
            if (!Space3D.TryFindView(target, out Vector3 eye)) return;
            string file = $"problem-{GameManager.m_ActiveScene}-{++problemPictures}-{item.name}.png";
            Photo.Take(Path.Combine(context.OutputDirectory, file), Vector3.MoveTowards(target, eye, 0.6f), target);
            context.Note($"{file}");
        }

        private static bool Rests(GearItem item)
        {
            Bounds bounds = BoundsOf(item);
            for (int x = -1; x <= 1; x++)
                for (int z = -1; z <= 1; z++)
                {
                    Vector3 from = bounds.center + new Vector3(x * bounds.extents.x * 0.5f, 0f, z * bounds.extents.z * 0.5f);
                    if (Space3D.Cast(from, Vector3.down, bounds.extents.y + 0.03f, out _)) return true;
                }
            return false;
        }

        /// Uses the visible shape. The items' own colliders are often bigger, to make them easy to click.
        private static string FindPenetration(GearItem item)
        {
            // Invisible shapes of stove plates, beds and table edges stick out about 3 cm; pictures showed nothing wrong.
            const float tolerance = 0.04f;
            var holder = new GameObject("ChaosLootTestProbe");
            try
            {
                BoxCollider probe = holder.AddComponent<BoxCollider>();
                probe.isTrigger = true;
                foreach (Renderer renderer in item.GetComponentsInChildren<Renderer>())
                {
                    if (!renderer.enabled) continue;
                    Transform shape = renderer.transform;
                    holder.transform.SetPositionAndRotation(shape.position, shape.rotation);
                    probe.center = Vector3.Scale(renderer.localBounds.center, shape.lossyScale);
                    probe.size = Vector3.Scale(renderer.localBounds.size, shape.lossyScale);
                    foreach (Collider other in Physics.OverlapBox(renderer.bounds.center, renderer.bounds.extents, Quaternion.identity,
                        Space3D.SurfaceMask, QueryTriggerInteraction.Ignore))
                    {
                        if (other.transform.IsChildOf(item.transform)) continue;
                        if (Physics.ComputePenetration(probe, holder.transform.position, holder.transform.rotation,
                                other, other.transform.position, other.transform.rotation, out _, out float depth)
                            && depth > tolerance)
                            return $"{other.name} by {depth * 100f:0} cm";
                    }
                }
                return null;
            }
            finally
            {
                UnityEngine.Object.DestroyImmediate(holder);
            }
        }

        private void CheckPlaces(List<(string Name, Vector3 Position)> expected)
        {
            List<(string Name, Vector3 Position)> actual = LooseItems();
            var missing = new List<string>();
            foreach (var (name, position) in expected)
            {
                int index = actual.FindIndex(a => a.Name == name && Vector3.Distance(a.Position, position) < PlaceTolerance);
                if (index >= 0) actual.RemoveAt(index);
                else missing.Add($"{name} from {Format(position)}");
            }
            CheckNone(missing, expected.Count);
        }

        private void CheckNone(List<string> problems, int count)
        {
            foreach (string problem in problems.Take(8)) context.Note(problem);
            Check.That(problems.Count == 0, $"{problems.Count} of {count} items");
        }

        private static List<(string Name, Vector3 Position)> LooseItems()
        {
            var list = new List<(string, Vector3)>();
            foreach (GearItem item in Scatterer.FindLooseItems()) list.Add((item.name, item.transform.position));
            return list;
        }

        private static Bounds BoundsOf(GearItem item)
        {
            Scatterer.TryGetBounds(item, out Bounds bounds);
            return bounds;
        }

        private static string Format(Vector3 v) => FormattableString.Invariant($"({v.x:0.00}, {v.y:0.00}, {v.z:0.00})");
    }
}
