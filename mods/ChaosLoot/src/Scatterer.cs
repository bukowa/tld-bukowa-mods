using Il2Cpp;
using MelonLoader;
using UnityEngine;

namespace ChaosLoot
{
    /// Moves loose items in the current interior to random flat surfaces.
    ///
    /// A candidate point is found by "walking" through open air from a place known to be inside
    /// the building (the player or an item), then looking straight down. Every step is a raycast
    /// that stops at obstacles, so a point behind a wall is not reachable.
    /// For furniture, a piece is chosen first, then its shelf, then a point on it.
    internal sealed class Scatterer
    {
        // Adds: Player 14, NoCollidePlayer 15, NPC 16, Gear 17, Corpse 20, InteractivePropNoCollidePlayer 24.
        private const int BlockerMask = Space3D.SurfaceMask | 1 << 14 | 1 << 15 | 1 << 16 | 1 << 17 | 1 << 20 | 1 << 24;

        private const float MaxReachHeight = 1.9f;
        private const float FurnitureHeight = 0.25f;
        private const float SupportTolerance = 0.04f;
        private const int SurveyPoints = 3000;
        private const int AttemptsPerShelf = 5;

        private readonly Config config;
        private readonly MelonLogger.Instance log;
        private readonly List<Original> undo = new();
        private readonly Dictionary<string, int> rejected = new();
        private string undoScene;
        private System.Random random;

        private readonly record struct Original(GearItem Item, Vector3 Position, Quaternion Rotation);
        private readonly record struct Spot(Vector3 Position, float Height, Collider Surface, FurnitureMap.Piece Piece);

        /// Piece is null for the floor.
        internal readonly record struct Move(GearItem Item, FurnitureMap.Piece Piece);

        /// What the last Scatter() did.
        internal List<Move> Moves { get; } = new();

        public Scatterer(Config config, MelonLogger.Instance log)
        {
            this.config = config;
            this.log = log;
        }

        public string Scatter()
        {
            if (!GameManager.GetWeatherComponent().IsIndoorEnvironment())
                return "the prototype works only inside buildings";

            string scene = GameManager.m_ActiveScene;
            if (undoScene != scene) undo.Clear();
            undoScene = scene;
            rejected.Clear();
            Moves.Clear();

            int seed = Environment.TickCount;
            random = new System.Random(seed);
            List<GearItem> items = FindLooseItems();
            log.Msg($"--- scatter in '{scene}', seed {seed}, {items.Count} loose items");

            var anchors = new List<Vector3> { GameManager.GetPlayerTransform().position + Vector3.up };
            foreach (GearItem item in items) anchors.Add(item.transform.position + Vector3.up * 0.1f);

            var watch = System.Diagnostics.Stopwatch.StartNew();
            FurnitureMap furniture = Survey(anchors);
            log.Msg($"  found {furniture.Pieces.Count} pieces of furniture in {watch.ElapsedMilliseconds} ms");
            rejected.Clear();

            int onFurniture = 0, onFloor = 0, failed = 0;
            foreach (GearItem item in items)
            {
                if (random.NextDouble() * 100 >= config.MoveChance) continue;

                var original = new Original(item, item.transform.position, item.transform.rotation);
                if (!TryMove(item, anchors, furniture, out Spot spot))
                {
                    item.transform.SetPositionAndRotation(original.Position, original.Rotation);
                    Physics.SyncTransforms();
                    failed++;
                    log.Msg($"  {item.name}: no spot found, stays");
                    continue;
                }

                if (!undo.Exists(o => o.Item == item)) undo.Add(original);
                Moves.Add(new Move(item, spot.Piece));
                if (spot.Height >= FurnitureHeight) onFurniture++; else onFloor++;
                log.Msg($"  {item.name}: {Format(original.Position)} -> {Format(item.transform.position)}, "
                    + $"moved {Vector3.Distance(original.Position, item.transform.position):0.0} m, "
                    + $"height {spot.Height:0.00} m, on '{PathOf(spot.Surface.transform)}' "
                    + $"[{LayerMask.LayerToName(spot.Surface.gameObject.layer)}]");
            }

            foreach (FurnitureMap.Piece piece in furniture.Pieces.OrderByDescending(p => p.Used))
                log.Msg($"  furniture '{piece.Name}': {piece.Used} items, {piece.Shelves.Count} shelves, "
                    + $"{piece.Shelves.Sum(s => s.Count)} points");
            log.Msg("  rejected points: " + string.Join(", ", rejected.Select(r => $"{r.Key} {r.Value}")));
            return $"furniture {onFurniture}, floor {onFloor}, unchanged {failed}";
        }

        public string Undo()
        {
            if (undo.Count == 0 || undoScene != GameManager.m_ActiveScene) return "nothing to undo";

            int restored = 0;
            foreach (Original original in undo)
            {
                // Items picked up since then stay with the player.
                if (original.Item == null || !IsLoose(original.Item)) continue;
                original.Item.transform.SetPositionAndRotation(original.Position, original.Rotation);
                restored++;
            }
            undo.Clear();
            Physics.SyncTransforms();
            return $"restored {restored}";
        }

        internal static List<GearItem> FindLooseItems()
        {
            var items = new List<GearItem>();
            foreach (GearItem item in GearManager.m_Gear)
                if (item != null && IsLoose(item)) items.Add(item);
            return items;
        }

        private static bool IsLoose(GearItem item)
        {
            return item.gameObject.activeInHierarchy
                && !item.m_InPlayerInventory && !item.m_InsideContainer && !item.m_IsHidden
                // Anything the player has already carried was put where it is on purpose.
                && !item.m_BeenInPlayerInventory
                && !item.m_CantDropItem
                && !item.IsAttachedToPlacePoint()
                && item.m_NarrativeCollectibleItem == null
                && item.m_MissionObject == null
                && item.m_BodyHarvest == null
                && item.m_Travois == null
                && item.m_InProgressCraftItem == null
                && !item.name.Contains("Key", StringComparison.OrdinalIgnoreCase);
        }

        private bool TryMove(GearItem item, List<Vector3> anchors, FurnitureMap furniture, out Spot spot)
        {
            Transform transform = item.transform;

            // Same resting pose the game gives a dropped item, plus a random turn.
            transform.rotation = Quaternion.identity;
            item.MaybeAdjustTransformWithDropDummy();
            transform.Rotate(Vector3.up, Range(0f, 360f), Space.World);

            spot = default;
            if (!TryGetBounds(item, out Bounds bounds))
            {
                Reject("no-renderer");
                return false;
            }
            Vector3 centerOffset = bounds.center - transform.position;
            Vector3 extents = bounds.extents;

            bool wantFurniture = random.NextDouble() * 100 < config.FurnitureChance;
            FurnitureMap.Piece piece = null;
            List<Vector3> shelf = null;
            for (int attempt = 0; attempt < config.Attempts; attempt++)
            {
                // After most attempts fail, try the other kind of place.
                bool useFurniture = furniture.Pieces.Count > 0 && wantFurniture == (attempt < config.Attempts * 3 / 4);
                if (useFurniture && (shelf == null || attempt % AttemptsPerShelf == 0))
                {
                    piece = Pick(furniture.Pieces);
                    shelf = Pick(piece.Shelves);
                }

                bool found = useFurniture ? TryFindPointNear(Pick(shelf), out RaycastHit hit) : TryFindPoint(anchors, out hit);
                if (!found || !TryCheckPoint(hit, out float height)) continue;
                if (useFurniture != height >= FurnitureHeight)
                {
                    Reject("wrong-height");
                    continue;
                }
                if (!ItemFits(item, hit.point, extents)) continue;
                Vector3 center = hit.point + Vector3.up * (extents.y + 0.003f);
                if (!Space3D.TryFindView(center, out _))
                {
                    Reject("hidden");
                    continue;
                }

                spot = new Spot(hit.point, height, hit.collider, useFurniture ? piece : null);
                if (useFurniture) piece.Used++;
                transform.position = center - centerOffset;
                Physics.SyncTransforms();
                return true;
            }
            return false;
        }

        /// Samples the whole interior to learn what furniture it has.
        private FurnitureMap Survey(List<Vector3> anchors)
        {
            var map = new FurnitureMap();
            for (int i = 0; i < SurveyPoints; i++)
            {
                if (!TryFindPoint(anchors, out RaycastHit hit) || !TryCheckPoint(hit, out float height)) continue;
                if (height >= FurnitureHeight) map.Add(hit.point, height, hit.collider);
            }
            map.Build();
            return map;
        }

        private bool TryFindPoint(List<Vector3> anchors, out RaycastHit hit)
        {
            Vector3 point = Pick(anchors);
            point += Vector3.up * Space3D.FreeDistance(point, Vector3.up, Range(0f, 1.5f));
            int hops = random.Next(1, 4);
            for (int i = 0; i < hops; i++) point = Step(point, Range(0.3f, 4f));
            return Space3D.Cast(point, Vector3.down, 4f, out hit) || Reject("no-surface");
        }

        /// A random point on the same shelf, close to a point already known to be good.
        private bool TryFindPointNear(Vector3 known, out RaycastHit hit)
        {
            Vector3 point = Step(known + Vector3.up * 0.05f, Range(0f, 0.4f));
            return Space3D.Cast(point, Vector3.down, 0.1f, out hit) || Reject("off-shelf");
        }

        private Vector3 Step(Vector3 point, float distance)
        {
            float angle = Range(0f, Mathf.PI * 2f);
            var direction = new Vector3(Mathf.Cos(angle), 0f, Mathf.Sin(angle));
            return point + direction * Space3D.FreeDistance(point, direction, distance);
        }

        /// The surface must be flat and within the player's reach.
        private bool TryCheckPoint(RaycastHit hit, out float height)
        {
            height = 0f;
            if (hit.normal.y < Space3D.MinFlatness) return Reject("slope");
            if (hit.collider.GetComponentInParent<GearItem>() != null) return Reject("on-item");
            if (!Space3D.TryFindStandingPlace(hit.point, out Vector3 standing)) return Reject("no-standing-place");
            height = hit.point.y - standing.y;
            return height <= MaxReachHeight || Reject("too-high");
        }

        private bool ItemFits(GearItem item, Vector3 point, Vector3 extents)
        {
            // All four corners must rest on the same level.
            for (int i = 0; i < 4; i++)
            {
                var corner = new Vector3((i & 1) == 0 ? extents.x : -extents.x, 0f, (i & 2) == 0 ? extents.z : -extents.z);
                Vector3 start = point + corner * 0.8f + Vector3.up * 0.05f;
                if (!Space3D.Cast(start, Vector3.down, 0.05f + SupportTolerance, out _)) return Reject("overhang");
            }

            // The space the item will fill must be empty.
            Vector3 half = Vector3.Max(extents - Vector3.one * 0.005f, Vector3.one * 0.005f);
            Vector3 center = point + Vector3.up * (extents.y + 0.015f);
            foreach (Collider other in Physics.OverlapBox(center, half, Quaternion.identity, BlockerMask, QueryTriggerInteraction.Ignore))
                if (!other.transform.IsChildOf(item.transform)) return Reject("occupied");
            return true;
        }

        internal static bool TryGetBounds(GearItem item, out Bounds bounds)
        {
            bounds = default;
            bool found = false;
            foreach (Renderer renderer in item.GetComponentsInChildren<Renderer>())
            {
                if (!renderer.enabled) continue;
                if (found) bounds.Encapsulate(renderer.bounds);
                else bounds = renderer.bounds;
                found = true;
            }
            return found;
        }

        private bool Reject(string reason)
        {
            rejected[reason] = rejected.GetValueOrDefault(reason) + 1;
            return false;
        }

        private T Pick<T>(List<T> list) => list[random.Next(list.Count)];

        private float Range(float min, float max) => min + (float)random.NextDouble() * (max - min);

        private static string Format(Vector3 v) => FormattableString.Invariant($"({v.x:0.0}, {v.y:0.0}, {v.z:0.0})");

        private static string PathOf(Transform transform)
            => transform.parent == null ? transform.name : transform.parent.name + "/" + transform.name;
    }
}
