using Il2Cpp;
using UnityEngine;

namespace ChaosLoot
{
    /// Where a person could walk when the map was made. Later it tells whether new furniture cuts something off.
    internal sealed class WalkMap
    {
        // Fine enough to find the way through a narrow door.
        private const float Step = 0.2f;
        private const float MaxStep = 0.35f;
        private const int MaxSpots = 30000;
        private const int SmallArea = 70;
        /// Cutting off a nook of this many spots (about 2 square metres) is fine.
        private const int MaxLost = 45;
        /// Furniture keeps this far from the place where one stands to open an exit.
        private const float DoorSpace = 0.8f;
        private const float MaxDoorDistance = 3f;
        private static readonly (int X, int Z)[] Sides = { (1, 0), (-1, 0), (0, 1), (0, -1) };

        private readonly Dictionary<(int, int, int), int> index = new();
        private readonly List<List<int>> neighbours = new();
        private readonly List<List<int>> areas;
        private readonly HashSet<int> doorSpots = new();
        private readonly bool[] free;

        public List<Vector3> Spots { get; } = new();
        public int Count => Spots.Count;

        /// Places to start exploring from: the player and the surroundings of loose items, on every floor.
        public static List<Vector3> FindStarts()
        {
            var starts = new List<Vector3> { GameManager.GetPlayerTransform().position };
            foreach (GearItem item in GearManager.m_Gear)
                if (item != null && item.gameObject.activeInHierarchy && !item.m_InPlayerInventory && !item.m_InsideContainer
                    && Space3D.TryFindStandingPlace(item.transform.position, out Vector3 place)) starts.Add(place);
            return starts;
        }

        public WalkMap(List<Vector3> starts)
        {
            foreach (Vector3 start in starts) AddFrom(start);

            areas = FindAreas(_ => true).Where(a => a.Count >= SmallArea).ToList();
            foreach (LoadScene door in UnityEngine.Object.FindObjectsOfType<LoadScene>())
            {
                Vector3 position = door.transform.position;
                float nearest = Enumerable.Range(0, Count).Select(i => DistanceToDoor(Spots[i], position)).DefaultIfEmpty(float.MaxValue).Min();
                if (nearest > MaxDoorDistance) continue;
                for (int i = 0; i < Count; i++)
                    if (DistanceToDoor(Spots[i], position) <= nearest + DoorSpace) doorSpots.Add(i);
            }
            free = new bool[Count];
            Clear();
        }

        /// Forgets all furniture.
        public void Clear() => Array.Fill(free, true);

        /// Takes new furniture into account, unless it causes a problem. Only its surroundings are measured.
        public bool TryBlock(Vector3 center, float radius)
        {
            var blocked = new List<int>();
            for (int i = 0; i < Count; i++)
            {
                if (!free[i] || (Spots[i] - center).sqrMagnitude > radius * radius || Space3D.PersonFits(Spots[i])) continue;
                free[i] = false;
                blocked.Add(i);
            }
            if (blocked.Count == 0 || Judge() == null) return true;
            foreach (int i in blocked) free[i] = true;
            return false;
        }

        /// Measures everything again. Null when nothing bigger than a nook is cut off and every exit is free.
        public string FindProblem()
        {
            for (int i = 0; i < Count; i++) free[i] = Space3D.PersonFits(Spots[i]);
            return Judge();
        }

        private string Judge()
        {
            if (doorSpots.Any(i => !free[i])) return "something stands at an exit";
            List<List<int>> now = FindAreas(i => free[i]);
            var reachable = new HashSet<int>();
            foreach (List<int> area in areas)
            {
                var members = new HashSet<int>(area);
                List<List<int>> parts = now.Where(a => members.Contains(a[0])).OrderByDescending(a => a.Count).ToList();
                if (parts.Count == 0) return "an area is full of furniture";
                if (parts.Count > 1 && parts[1].Count > MaxLost) return $"{parts[1].Count} spots cut off";
                List<int> largest = parts[0];
                reachable.UnionWith(largest);
            }
            return doorSpots.All(reachable.Contains) ? null : "an exit cannot be reached";
        }

        private static float DistanceToDoor(Vector3 spot, Vector3 door)
            => Mathf.Abs(spot.y - door.y) < 2.2f ? new Vector2(spot.x - door.x, spot.z - door.z).magnitude : float.MaxValue;

        private void AddFrom(Vector3 start)
        {
            if (!TryAdd(start + Vector3.up * 0.3f, out int first, out bool isNew) || !isNew) return;
            var queue = new Queue<int>();
            queue.Enqueue(first);
            while (queue.Count > 0 && Count < MaxSpots)
            {
                int current = queue.Dequeue();
                Vector3 from = Spots[current];
                foreach (var (x, z) in Sides)
                {
                    Vector3 direction = new(x, 0f, z);
                    Vector3 chest = from + Vector3.up * 0.9f;
                    if (Space3D.Cast(chest, direction, Step, out _)) continue;
                    if (!TryAdd(from + direction * Step + Vector3.up * (MaxStep + 0.05f), out int next, out isNew)) continue;
                    if (Mathf.Abs(Spots[next].y - from.y) > MaxStep) continue;
                    if (!neighbours[current].Contains(next)) neighbours[current].Add(next);
                    if (!neighbours[next].Contains(current)) neighbours[next].Add(current);
                    if (isNew) queue.Enqueue(next);
                }
            }
        }

        private bool TryAdd(Vector3 above, out int spot, out bool isNew)
        {
            spot = -1;
            isNew = false;
            above.x = Mathf.Round(above.x / Step) * Step;
            above.z = Mathf.Round(above.z / Step) * Step;
            if (!Space3D.Cast(above, Vector3.down, 1f, out RaycastHit floor) || floor.normal.y < 0.6f) return false;
            if (!Space3D.PersonFits(floor.point)) return false;

            var key = (Mathf.RoundToInt(above.x / Step), Mathf.RoundToInt(floor.point.y / Step), Mathf.RoundToInt(above.z / Step));
            if (index.TryGetValue(key, out spot)) return true;
            spot = Count;
            isNew = true;
            index.Add(key, spot);
            Spots.Add(floor.point);
            neighbours.Add(new List<int>());
            return true;
        }

        private List<List<int>> FindAreas(Func<int, bool> isFree)
        {
            var result = new List<List<int>>();
            var seen = new bool[Count];
            for (int start = 0; start < Count; start++)
            {
                if (seen[start] || !isFree(start)) continue;
                var area = new List<int> { start };
                seen[start] = true;
                for (int i = 0; i < area.Count; i++)
                    foreach (int next in neighbours[area[i]])
                    {
                        if (seen[next] || !isFree(next)) continue;
                        seen[next] = true;
                        area.Add(next);
                    }
                result.Add(area);
            }
            return result;
        }
    }
}
