using UnityEngine;

namespace ChaosLoot
{
    /// Raycast helpers. Interiors have no navmesh (checked in CampOffice), so free space is found by probing.
    internal static class Space3D
    {
        // Same layers the game uses when it drops an item on the ground.
        public const int SurfaceMask = 0x180c1b41;
        public const float MinFlatness = 0.97f;

        // The player's CharacterController has a radius of 0.3 m (measured in the game).
        private const float BodyRadius = 0.32f;
        private const float BodyHeight = 1.5f;
        private const float StepOver = 0.1f;
        private static readonly float[] StandDistances = { 0.5f, 0.9f };

        public static bool Cast(Vector3 from, Vector3 direction, float distance, out RaycastHit hit)
            => Physics.Raycast(from, direction, out hit, distance, SurfaceMask, QueryTriggerInteraction.Ignore);

        /// How far one can go in this direction, up to the wanted distance, keeping off obstacles.
        public static float FreeDistance(Vector3 from, Vector3 direction, float wanted)
        {
            const float margin = 0.08f;
            return Cast(from, direction, wanted + margin, out RaycastHit hit)
                ? Mathf.Max(0f, hit.distance - margin)
                : wanted;
        }

        /// Finds the lowest place next to the point where a person fits, with a clear way to the point.
        public static bool TryFindStandingPlace(Vector3 point, out Vector3 place)
        {
            place = default;
            bool found = false;
            Vector3 start = point + Vector3.up * 0.1f;
            for (int i = 0; i < 8; i++)
            {
                float angle = i * Mathf.PI / 4f;
                var direction = new Vector3(Mathf.Cos(angle), 0f, Mathf.Sin(angle));
                foreach (float distance in StandDistances)
                {
                    if (Cast(start, direction, distance, out _)) break;
                    if (!Cast(start + direction * distance, Vector3.down, 3f, out RaycastHit floor)) continue;
                    if (floor.normal.y < MinFlatness || !PersonFits(floor.point)) continue;
                    if (found && floor.point.y >= place.y) continue;
                    place = floor.point;
                    found = true;
                }
            }
            return found;
        }

        /// A place to stand from which nothing blocks the view, standing or crouching.
        public static bool TryFindView(Vector3 target, out Vector3 eye)
        {
            eye = default;
            foreach (float distance in new[] { 0.9f, 0.6f, 1.3f })
                for (int i = 0; i < 12; i++)
                {
                    float angle = i * Mathf.PI / 6f;
                    Vector3 beside = target + new Vector3(Mathf.Cos(angle), 0f, Mathf.Sin(angle)) * distance;
                    if (!Cast(beside, Vector3.down, 2.5f, out RaycastHit floor)) continue;
                    if (!PersonFits(floor.point)) continue;
                    foreach (float height in new[] { 1.6f, 0.9f })
                    {
                        eye = floor.point + Vector3.up * height;
                        Vector3 line = target - eye;
                        if (!Cast(eye, line.normalized, line.magnitude - 0.05f, out _)) return true;
                    }
                }
            return false;
        }

        public static bool PersonFits(Vector3 floor)
        {
            Vector3 bottom = floor + Vector3.up * (BodyRadius + StepOver);
            Vector3 top = floor + Vector3.up * (BodyHeight - BodyRadius);
            return !Physics.CheckCapsule(bottom, top, BodyRadius, SurfaceMask, QueryTriggerInteraction.Ignore);
        }
    }
}
