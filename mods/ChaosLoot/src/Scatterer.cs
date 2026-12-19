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
    internal sealed class Scatterer
    {
        // Adds: Player 14, NoCollidePlayer 15, NPC 16, Gear 17, Corpse 20, InteractivePropNoCollidePlayer 24.
        private const int BlockerMask = Space3D.SurfaceMask | 1 << 14 | 1 << 15 | 1 << 16 | 1 << 17 | 1 << 20 | 1 << 24;

        private const float MaxReachHeight = 1.9f;
        private const float FurnitureHeight = 0.25f;
        private const float SupportTolerance = 0.04f;

        private readonly Config config;
        private readonly MelonLogger.Instance log;
        private readonly List<Original> undo = new();
        private readonly Dictionary<string, int> rejected = new();
        private string undoScene;
        private System.Random random;

        private readonly record struct Original(GearItem Item, Vector3 Position, Quaternion Rotation);
        private readonly record struct Spot(Vector3 Position, float Height, Collider Surface);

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

            int seed = Environment.TickCount;
            random = new System.Random(seed);
            List<GearItem> items = FindLooseItems();
            log.Msg($"--- scatter in '{scene}', seed {seed}, {items.Count} loose items");

            var anchors = new List<Vector3> { GameManager.GetPlayerTransform().position + Vector3.up };
            foreach (GearItem item in items) anchors.Add(item.transform.position + Vector3.up * 0.1f);

            int onFurniture = 0, onFloor = 0, failed = 0;
            foreach (GearItem item in items)
            {
                if (random.NextDouble() * 100 >= config.MoveChance) continue;

                var original = new Original(item, item.transform.position, item.transform.rotation);
                if (!TryMove(item, anchors, out Spot spot))
                {
                    item.transform.SetPositionAndRotation(original.Position, original.Rotation);
                    Physics.SyncTransforms();
                    failed++;
                    log.Msg($"  {item.name}: no spot found, stays");
                    continue;
                }

                if (!undo.Exists(o => o.Item == item)) undo.Add(original);
                if (spot.Height >= FurnitureHeight) onFurniture++; else onFloor++;
                log.Msg($"  {item.name}: {Format(original.Position)} -> {Format(item.transform.position)}, "
                    + $"moved {Vector3.Distance(original.Position, item.transform.position):0.0} m, "
                    + $"height {spot.Height:0.00} m, on '{PathOf(spot.Surface.transform)}' "
                    + $"[{LayerMask.LayerToName(spot.Surface.gameObject.layer)}]");
            }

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

        private static List<GearItem> FindLooseItems()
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

        private bool TryMove(GearItem item, List<Vector3> anchors, out Spot spot)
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
            for (int attempt = 0; attempt < config.Attempts; attempt++)
            {
                // After most attempts fail to find furniture, accept the floor too.
                bool furnitureOnly = wantFurniture && attempt < config.Attempts * 3 / 4;
                if (!TryFindSpot(item, anchors, extents, furnitureOnly, out spot)) continue;

                Vector3 center = spot.Position + Vector3.up * (extents.y + 0.003f);
                transform.position = center - centerOffset;
                Physics.SyncTransforms();
                return true;
            }
            return false;
        }

        private bool TryFindSpot(GearItem item, List<Vector3> anchors, Vector3 extents, bool furnitureOnly, out Spot spot)
        {
            spot = default;

            Vector3 point = anchors[random.Next(anchors.Count)];
            point += Vector3.up * Space3D.FreeDistance(point, Vector3.up, Range(0f, 1.5f));
            int hops = random.Next(1, 4);
            for (int i = 0; i < hops; i++)
            {
                float angle = Range(0f, Mathf.PI * 2f);
                var direction = new Vector3(Mathf.Cos(angle), 0f, Mathf.Sin(angle));
                point += direction * Space3D.FreeDistance(point, direction, Range(0.3f, 4f));
            }

            if (!Space3D.Cast(point, Vector3.down, 4f, out RaycastHit hit)) return Reject("no-surface");
            if (hit.normal.y < Space3D.MinFlatness) return Reject("slope");
            if (hit.collider.GetComponentInParent<GearItem>() != null) return Reject("on-item");

            if (!Space3D.TryFindStandingPlace(hit.point, out Vector3 standing)) return Reject("no-standing-place");
            float height = hit.point.y - standing.y;
            if (height > MaxReachHeight) return Reject("too-high");
            if (furnitureOnly && height < FurnitureHeight) return Reject("floor-skipped");

            // All four corners must rest on the same level.
            for (int i = 0; i < 4; i++)
            {
                var corner = new Vector3((i & 1) == 0 ? extents.x : -extents.x, 0f, (i & 2) == 0 ? extents.z : -extents.z);
                Vector3 start = hit.point + corner * 0.8f + Vector3.up * 0.05f;
                if (!Space3D.Cast(start, Vector3.down, 0.05f + SupportTolerance, out _)) return Reject("overhang");
            }

            // The space the item will fill must be empty.
            Vector3 half = Vector3.Max(extents - Vector3.one * 0.005f, Vector3.one * 0.005f);
            Vector3 center = hit.point + Vector3.up * (extents.y + 0.015f);
            foreach (Collider other in Physics.OverlapBox(center, half, Quaternion.identity, BlockerMask, QueryTriggerInteraction.Ignore))
                if (!other.transform.IsChildOf(item.transform)) return Reject("occupied");

            spot = new Spot(hit.point, height, hit.collider);
            return true;
        }

        private static bool TryGetBounds(GearItem item, out Bounds bounds)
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

        private float Range(float min, float max) => min + (float)random.NextDouble() * (max - min);

        private static string Format(Vector3 v) => FormattableString.Invariant($"({v.x:0.0}, {v.y:0.0}, {v.z:0.0})");

        private static string PathOf(Transform transform)
            => transform.parent == null ? transform.name : transform.parent.name + "/" + transform.name;
    }
}
