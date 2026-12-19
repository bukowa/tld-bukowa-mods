using HarmonyLib;
using Il2Cpp;
using Il2CppTLD.Placement;
using UnityEngine;

namespace ChaosLoot
{
    /// Adds "Destroy (free)" next to "Destroy" in the game's decorating mode: no time, no calories. It is the
    /// way out when a piece of furniture ends up somewhere it should not be.
    [HarmonyPatch(typeof(DecorationItem), nameof(DecorationItem.SetupInteraction))]
    internal static class FreeDestroy
    {
        internal const string Label = "Destroy (free)";

        private static void Postfix(DecorationItem __instance)
        {
            if (!GameManager.GetSafehouseManager().IsCustomizing() || __instance.IsCorpseRemoval()) return;
            DecorationItem item = __instance;
            item.m_ItemData.Add(new ActionPickerItemData("ico_safehouse_destroy", Label, (Action)(() => Destroy(item))));
        }

        private static void Destroy(DecorationItem item)
        {
            if (item == null) return;
            GameObject target = item.gameObject;

            // The same limits the game has, so that no loot is lost.
            if (Container.HasNonSearchedContainer(target) || Container.HasNonEmptyContainer(target) || GearPlacePoint.HasNonEmptyPlacePoint(target))
            {
                Refuse("Search and empty it first");
                return;
            }
            foreach (Fire fire in target.GetComponentsInChildren<Fire>())
            {
                if (!fire.IsBurning() && !fire.HasAttachedCookables()) continue;
                Refuse("Put out the fire and take everything off it first");
                return;
            }

            BreakDown breakDown = target.GetComponentInChildren<BreakDown>();
            Placeable placeable = target.GetComponent<Placeable>();
            if (breakDown != null) breakDown.StickSurfaceObjectsToGround(false);
            item.RemoveFromHierarchy();
            if (breakDown != null) breakDown.DoBreakDown(false);
            target.SetActive(false);
            if (placeable != null) PlaceableManager.Remove(placeable);
        }

        private static void Refuse(string reason)
        {
            GameAudioManager.PlayGUIError();
            HUDMessage.AddMessage(reason, false, false);
        }
    }
}
