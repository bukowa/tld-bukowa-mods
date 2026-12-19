using UnityEngine;

namespace ChaosLoot
{
    /// Groups the surfaces found in a room into pieces of furniture and their shelves, so that a long
    /// counter is no more likely to be chosen than a small table.
    internal sealed class FurnitureMap
    {
        private const float MinFootprint = 0.25f;
        private const float ClutterHeight = 0.25f;
        private const float ShelfGap = 0.12f;
        private const float TouchDistance = 0.1f;
        // Ground 8, TerrainObject 9, Buildings 11, GroundNoNavmesh 28.
        private const int BuildingMask = 1 << 8 | 1 << 9 | 1 << 11 | 1 << 28;

        private readonly Dictionary<int, Part> parts = new();

        public List<Piece> Pieces { get; } = new();

        public sealed class Piece
        {
            public string Name;
            public string Label;
            public int Used;
            public readonly List<List<Vector3>> Shelves = new();
        }

        /// One object in the scene. Touching parts of the same kind form one piece.
        private sealed class Part
        {
            public string Name;
            public string Family;
            public bool IsBuilding;
            public Bounds Bounds;
            public Part Owner;
            public readonly List<Vector3> Points = new();

            public Part Root => Owner == null ? this : Owner.Root;
        }

        public void Add(Vector3 point, float height, Collider surface)
        {
            Part part = PartOf(surface);

            // A calendar or a laptop on a table counts as the table.
            float floor = point.y - height;
            for (int depth = 0; depth < 3 && !part.IsBuilding && part.Bounds.min.y - floor > ClutterHeight; depth++)
            {
                Vector3 bottom = part.Bounds.center;
                bottom.y = part.Bounds.min.y + 0.02f;
                if (!Space3D.Cast(bottom, Vector3.down, 0.08f, out RaycastHit below)) break;
                Part support = PartOf(below.collider);
                if (support == part || support.IsBuilding) break;
                part = support;
            }
            part.Points.Add(point);
        }

        public void Build()
        {
            List<Part> used = parts.Values.Where(p => p.Points.Count > 0).ToList();
            for (int i = 0; i < used.Count; i++)
            {
                for (int j = i + 1; j < used.Count; j++)
                {
                    Part a = used[i], b = used[j];
                    if (a.IsBuilding || b.IsBuilding || a.Family != b.Family || a.Root == b.Root) continue;
                    Bounds reach = a.Bounds;
                    reach.Expand(TouchDistance * 2f);
                    if (reach.Intersects(b.Bounds)) b.Root.Owner = a.Root;
                }
            }

            foreach (var group in used.GroupBy(p => p.Root))
            {
                Bounds bounds = group.Key.Bounds;
                foreach (Part part in group) bounds.Encapsulate(part.Bounds);
                if (Mathf.Min(bounds.size.x, bounds.size.z) < MinFootprint) continue;

                var piece = new Piece
                {
                    Name = group.Key.Name,
                    Label = FormattableString.Invariant($"{group.Key.Name} ({bounds.center.x:0.0}, {bounds.center.y:0.0}, {bounds.center.z:0.0})"),
                };
                float last = float.NegativeInfinity;
                var points = new List<Vector3>();
                foreach (Part part in group) points.AddRange(part.Points);
                points.Sort((a, b) => a.y.CompareTo(b.y));
                foreach (Vector3 point in points)
                {
                    if (point.y - last > ShelfGap) piece.Shelves.Add(new List<Vector3>());
                    piece.Shelves[^1].Add(point);
                    last = point.y;
                }
                Pieces.Add(piece);
            }
        }

        private Part PartOf(Collider collider)
        {
            Transform root = collider.transform;
            bool isBuilding = (BuildingMask >> collider.gameObject.layer & 1) != 0;
            while (!isBuilding && root.parent != null && IsObjectName(root.parent.name)) root = root.parent;

            int id = root.GetInstanceID();
            if (parts.TryGetValue(id, out Part part))
            {
                part.Bounds.Encapsulate(collider.bounds);
                return part;
            }
            part = new Part { Name = root.name, Family = FamilyOf(root.name), IsBuilding = isBuilding, Bounds = collider.bounds };
            parts.Add(id, part);
            return part;
        }

        private static bool IsObjectName(string name)
            => name.StartsWith("OBJ_", StringComparison.OrdinalIgnoreCase)
            || name.StartsWith("INTERACTIVE_", StringComparison.OrdinalIgnoreCase)
            || name.StartsWith("CONTAINER_", StringComparison.OrdinalIgnoreCase);

        /// "OBJ_CounterLong_Prefab" and "OBJ_CounterCorner_Prefab" are both "Counter".
        internal static string FamilyOf(string name)
        {
            int start = name.IndexOf('_') + 1;
            int end = start + 1;
            while (end < name.Length && char.IsLower(name[end])) end++;
            return end <= name.Length ? name[start..end] : name;
        }
    }
}
