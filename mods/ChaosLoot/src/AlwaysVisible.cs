using HarmonyLib;
using Il2Cpp;

namespace ChaosLoot
{
    /// The game hides the furniture of rooms it thinks the player cannot see, and it assigns a piece to a room
    /// by its middle. That was checked by hand for the original layout only: a piece next to a doorway could
    /// vanish in front of the player. So furniture is never assigned to a room and always stays visible.
    [HarmonyPatch(typeof(BoxSectorManager), nameof(BoxSectorManager.MaybeAddDecorationIntoSystem))]
    internal static class AlwaysVisible
    {
        private static bool Prefix() => false;
    }
}
