using Il2Cpp;
using Il2CppTLD.Placement;
using MelonLoader;
using UnityEngine;

namespace ChaosLoot
{
    /// Furnishes the current interior from scratch with its own furniture. Every piece takes along what
    /// stands on it and keeps the same side to a wall. The game saves the new layout by itself.
    internal sealed class Furnisher
    {
        private const int BuildingMask = 1 << 8 | 1 << 11;
        private const int Tries = 12;
        private const int AttemptsPerPiece = 400;
        private const int PathChecksPerPiece = 25;
        private const float WallDistance = 0.35f;
        private static readonly Vector3 Aside = Vector3.up * 200f;

        // Connected to pipes, chimneys or the wall. Pictures are not furniture, and the game itself drops one in
        // FarmHouseA to a fixed height on every load.
        private static readonly string[] Fixed = { "PictureFrame", "Stove", "Sink", "Bath", "Toilet", "Shower", "Fireplace", "Radiator", "Furnace" };

        private readonly MelonLogger.Instance log;
        private System.Random random;

        internal readonly record struct Pose(Transform Transform, Vector3 Position, Quaternion Rotation);

        internal sealed class Piece
        {
            public DecorationItem Item;
            public readonly List<Pose> Group = new();
            /// Size in the frame turned by Yaw, relative to the pivot.
            public Bounds Box;
            public float Yaw;
            public bool AtWall;
            public float BackYaw;
            public float WallGap;
            public Vector3 Start => Group[0].Position;
        }

        /// What the last Furnish() moved.
        internal List<Piece> Pieces { get; private set; } = new();

        /// Where one can walk when all furniture is taken out.
        internal WalkMap Paths { get; private set; }

        public Furnisher(MelonLogger.Instance log) => this.log = log;

        public string Furnish()
        {
            if (!GameManager.GetWeatherComponent().IsIndoorEnvironment())
                return "refurnishing works only inside buildings";

            int seed = Environment.TickCount;
            random = new System.Random(seed);
            var watch = System.Diagnostics.Stopwatch.StartNew();
            // The game hides furniture in rooms the player does not see; without this it would be skipped.
            if (BoxSectorManager.s_Instance != null) BoxSectorManager.s_Instance.ForceAllActive();
            List<Vector3> starts = WalkMap.FindStarts();
            Pieces = FindPieces();
            AttachGear(Pieces);
            TakeOut();
            Paths = new WalkMap(starts);
            log.Msg($"--- refurnish '{GameManager.m_ActiveScene}', seed {seed}, {Pieces.Count} pieces, {Paths.Count} walkable spots");

            for (int attempt = 1; attempt <= Tries && Pieces.Count > 0 && Paths.Count > 0; attempt++)
            {
                TakeOut();
                Paths.Clear();
                int noRoom = 0;
                foreach (Piece piece in Pieces.OrderByDescending(p => p.Box.size.x * p.Box.size.y * p.Box.size.z))
                    if (!TryPlace(piece)) noRoom++;
                if (noRoom == 0)
                {
                    TellGame();
                    log.Msg($"  done in {watch.ElapsedMilliseconds} ms, attempt {attempt}");
                    return $"new layout, {Pieces.Count} pieces of furniture";
                }
                log.Msg($"  attempt {attempt}: no room for {noRoom} pieces");
            }

            foreach (Piece piece in Pieces) PutBack(piece, Vector3.zero);
            TellGame();
            return "no good layout found, nothing changed";
        }

        /// Removes the furniture from the rooms it was assigned to, so that it is never hidden (see AlwaysVisible).
        private static void TellGame()
        {
            Physics.SyncTransforms();
            DecorationItem.ReassignBoxSectors();
        }

        private void TakeOut()
        {
            foreach (Piece piece in Pieces) PutBack(piece, Aside);
            Physics.SyncTransforms();
        }

        private static void PutBack(Piece piece, Vector3 offset)
        {
            foreach (Pose pose in piece.Group) pose.Transform.SetPositionAndRotation(pose.Position + offset, pose.Rotation);
        }

        private static List<Piece> FindPieces()
        {
            var pieces = new List<Piece>();
            foreach (DecorationItem item in UnityEngine.Object.FindObjectsOfType<DecorationItem>())
            {
                if (item.DecorationParent != null || item.GetComponent<Placeable>() == null) continue;
                if (Fixed.Any(f => item.name.Contains(f, StringComparison.OrdinalIgnoreCase))) continue;
                if (Describe(item) is Piece piece) pieces.Add(piece);
            }
            return pieces;
        }

        /// Null for things that are small, flat or do not stand on the building's floor.
        private static Piece Describe(DecorationItem item)
        {
            Transform transform = item.transform;
            var piece = new Piece { Item = item, Yaw = transform.eulerAngles.y };
            Quaternion turn = Quaternion.Euler(0f, piece.Yaw, 0f);
            Quaternion inverse = Quaternion.Inverse(turn);
            bool any = false;
            foreach (Renderer renderer in item.GetComponentsInChildren<Renderer>())
            {
                if (!renderer.enabled || renderer.GetComponentInParent<GearItem>() != null) continue;
                Bounds bounds = renderer.localBounds;
                for (int i = 0; i < 8; i++)
                {
                    var sign = new Vector3((i & 1) == 0 ? -1f : 1f, (i & 2) == 0 ? -1f : 1f, (i & 4) == 0 ? -1f : 1f);
                    Vector3 corner = renderer.transform.TransformPoint(bounds.center + Vector3.Scale(bounds.extents, sign));
                    Vector3 local = inverse * (corner - transform.position);
                    if (any) piece.Box.Encapsulate(local);
                    else piece.Box = new Bounds(local, Vector3.zero);
                    any = true;
                }
            }
            Vector3 size = piece.Box.size;
            if (!any || size.x * size.z < 0.06f || size.y < 0.2f) return null;

            Vector3 center = transform.position + turn * piece.Box.center;
            Vector3 low = new(center.x, transform.position.y + piece.Box.min.y + 0.3f, center.z);
            if (!Physics.Raycast(low, Vector3.down, out _, 0.45f, BuildingMask, QueryTriggerInteraction.Ignore)) return null;

            for (int side = 0; side < 4; side++)
            {
                Vector3 direction = Quaternion.Euler(0f, piece.Yaw + side * 90f, 0f) * Vector3.forward;
                float half = side % 2 == 0 ? piece.Box.extents.z : piece.Box.extents.x;
                if (!Physics.Raycast(low + Vector3.up * 0.2f, direction, out RaycastHit wall, half + WallDistance, BuildingMask, QueryTriggerInteraction.Ignore)) continue;
                float gap = wall.distance - half;
                if (piece.AtWall && gap >= piece.WallGap) continue;
                piece.AtWall = true;
                piece.WallGap = gap;
                piece.BackYaw = side * 90f;
            }
            piece.WallGap = Mathf.Max(0.02f, piece.WallGap);
            Collect(item, piece.Group);
            return piece;
        }

        private static void Collect(DecorationItem item, List<Pose> group)
        {
            group.Add(PoseOf(item.transform));
            foreach (DecorationItem child in item.DecorationChildren)
                if (child != null && !child.transform.IsChildOf(item.transform)) Collect(child, group);
        }

        private static Pose PoseOf(Transform transform) => new(transform, transform.position, transform.rotation);

        private static void AttachGear(List<Piece> pieces)
        {
            foreach (GearItem gear in GearManager.m_Gear)
            {
                if (gear == null || !gear.gameObject.activeInHierarchy || gear.m_InPlayerInventory || gear.m_InsideContainer) continue;
                foreach (Piece piece in pieces)
                {
                    Vector3 local = Quaternion.Inverse(Quaternion.Euler(0f, piece.Yaw, 0f)) * (gear.transform.position - piece.Start) - piece.Box.center;
                    Vector3 extents = piece.Box.extents;
                    if (Mathf.Abs(local.x) > extents.x || Mathf.Abs(local.z) > extents.z || Mathf.Abs(local.y) > extents.y + 0.15f) continue;
                    if (!gear.transform.IsChildOf(piece.Item.transform)) piece.Group.Add(PoseOf(gear.transform));
                    break;
                }
            }
        }

        private bool TryPlace(Piece piece)
        {
            List<Vector3> floor = Paths.Spots;
            int pathChecks = 0;
            Vector3 player = GameManager.GetPlayerTransform().position;
            for (int attempt = 0; attempt < AttemptsPerPiece; attempt++)
            {
                Vector3 point = floor[random.Next(floor.Count)];
                float yaw = (float)random.NextDouble() * 360f;
                if (piece.AtWall)
                {
                    Vector3 direction = Quaternion.Euler(0f, piece.Yaw + random.Next(4) * 90f, 0f) * Vector3.forward;
                    if (!Space3D.Cast(point + Vector3.up * 0.5f, direction, 4f, out RaycastHit wall)) continue;
                    if ((1 << wall.collider.gameObject.layer & BuildingMask) == 0 || Mathf.Abs(wall.normal.y) > 0.1f) continue;
                    yaw = Quaternion.LookRotation(-wall.normal).eulerAngles.y - piece.BackYaw;
                    float depth = piece.BackYaw % 180f == 0f ? piece.Box.extents.z : piece.Box.extents.x;
                    point = new Vector3(wall.point.x, point.y, wall.point.z) + wall.normal * (depth + piece.WallGap);
                }
                if (!Fits(piece, point, Quaternion.Euler(0f, yaw, 0f), player)) continue;
                MoveTo(piece, point, yaw);
                if (Paths.TryBlock(point, piece.Box.extents.magnitude + 1.5f)) return true;
                PutBack(piece, Aside);
                Physics.SyncTransforms();
                if (++pathChecks == PathChecksPerPiece) return false;
            }
            return false;
        }

        private static bool Fits(Piece piece, Vector3 point, Quaternion turn, Vector3 player)
        {
            Vector3 extents = piece.Box.extents;
            Vector3 toPlayer = Quaternion.Inverse(turn) * (player - point);
            if (Mathf.Abs(toPlayer.x) < extents.x + 0.4f && Mathf.Abs(toPlayer.z) < extents.z + 0.4f && Mathf.Abs(toPlayer.y) < 2f) return false;

            Vector3 center = point + Vector3.up * (extents.y + 0.06f);
            Vector3 half = Vector3.Max(extents - new Vector3(0.01f, 0.02f, 0.01f), Vector3.one * 0.02f);
            if (Physics.CheckBox(center, half, turn, Space3D.SurfaceMask, QueryTriggerInteraction.Ignore)) return false;

            for (int i = 0; i < 4; i++)
            {
                var corner = new Vector3((i & 1) == 0 ? -extents.x : extents.x, 0f, (i & 2) == 0 ? -extents.z : extents.z);
                if (!Space3D.Cast(point + turn * corner * 0.9f + Vector3.up * 0.1f, Vector3.down, 0.15f, out _)) return false;
            }
            return true;
        }

        private static void MoveTo(Piece piece, Vector3 point, float yaw)
        {
            Quaternion turn = Quaternion.Euler(0f, yaw, 0f);
            Vector3 pivot = point - turn * new Vector3(piece.Box.center.x, 0f, piece.Box.center.z) - Vector3.up * piece.Box.min.y;
            Quaternion by = Quaternion.Euler(0f, yaw - piece.Yaw, 0f);
            foreach (Pose pose in piece.Group)
                pose.Transform.SetPositionAndRotation(pivot + by * (pose.Position - piece.Start), by * pose.Rotation);
            Physics.SyncTransforms();
        }
    }
}
