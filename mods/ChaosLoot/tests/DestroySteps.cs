using System.Collections;
using Il2Cpp;
using Il2CppTLD.Placement;
using TestRunner;
using UnityEngine;

namespace ChaosLoot.Tests
{
    public sealed class DestroySteps : IDisposable
    {
        private readonly TestContext context;
        private readonly List<DecorationItem> onTop = new();
        private DecorationItem item;
        private float hours;

        public DestroySteps(TestContext context) => this.context = context;

        public void Dispose() => GameManager.GetSafehouseManager().TryStopCustomizing();

        [Step("I am decorating the house")]
        public IEnumerator Decorate()
        {
            SafehouseManager manager = GameManager.GetSafehouseManager();
            if (!manager.TryStartCustomizing()) throw new InvalidOperationException("the game refused to start decorating");
            for (int i = 0; i < 30; i++) yield return null;
            if (!manager.IsCustomizing()) throw new InvalidOperationException("not decorating");
        }

        [Step("I choose \"(.+)\" on a piece of furniture with things on it")]
        public IEnumerator Choose(string label)
        {
            item = UnityEngine.Object.FindObjectsOfType<DecorationItem>()
                .Where(i => i.HasChildren() && i.DecorationParent == null && i.GetComponentInChildren<BreakDown>() != null
                    && i.GetComponentInChildren<Container>() == null && i.GetComponentInChildren<Fire>() == null
                    && i.GetComponentInChildren<GearPlacePoint>() == null && i.GetComponent<Placeable>() != null)
                .OrderByDescending(i => i.DecorationChildren.Count).FirstOrDefault();
            if (item == null) throw new InvalidOperationException("no suitable furniture");
            foreach (DecorationItem child in item.DecorationChildren) onTop.Add(child);
            context.State["destroyed"] = item.GetComponent<Placeable>().m_Guid;
            context.Note($"{item.name} with {onTop.Count} things on it");

            item.InitializeInteraction();
            ActionPickerItemData choice = null;
            foreach (ActionPickerItemData data in item.m_ItemData) if (data.m_LocID == label) choice = data;
            if (choice == null) throw new InvalidOperationException($"'{label}' is not in the menu");
            hours = GameManager.GetTimeOfDayComponent().GetHoursPlayedNotPaused();
            choice.m_Callback.Invoke();
            for (int i = 0; i < 10; i++) yield return null;
        }

        [Step("it is gone at once")]
        public void Gone()
        {
            Check.That(!item.gameObject.activeInHierarchy, "it is still there");
            float passed = GameManager.GetTimeOfDayComponent().GetHoursPlayedNotPaused() - hours;
            Check.That(passed < 0.05f, $"it took {passed:0.00} hours");
        }

        [Step("the things that stood on it do not hang in the air")]
        public void Fell()
        {
            var hanging = new List<string>();
            foreach (DecorationItem thing in onTop)
            {
                if (thing == null || !thing.gameObject.activeInHierarchy) continue;
                Bounds bounds = default;
                bool any = false;
                foreach (Renderer renderer in thing.GetComponentsInChildren<Renderer>())
                {
                    if (any) bounds.Encapsulate(renderer.bounds); else bounds = renderer.bounds;
                    any = true;
                }
                if (any && !Space3D.Cast(bounds.center, Vector3.down, bounds.extents.y + 0.08f, out _)) hanging.Add(thing.name);
            }
            foreach (string name in hanging.Take(8)) context.Note(name);
            Check.That(hanging.Count == 0, $"{hanging.Count} of {onTop.Count}");
        }

        [Step("I stop decorating")]
        public IEnumerator Stop()
        {
            GameManager.GetSafehouseManager().TryStopCustomizing();
            for (int i = 0; i < 30; i++) yield return null;
        }

        [Step("the destroyed furniture is still gone")]
        public void StillGone()
        {
            foreach (Placeable placeable in UnityEngine.Object.FindObjectsOfType<Placeable>())
                Check.That(placeable.m_Guid != context.State["destroyed"], $"{placeable.name} is back");
        }
    }
}
