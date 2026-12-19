using Il2Cpp;
using MelonLoader;
using UnityEngine;

namespace ChaosLoot
{
    /// Testing aid: loads a furnished interior the way a door does, then makes sure the player stands inside.
    internal sealed class HouseTeleport
    {
        private static readonly string[] Houses =
            { "CampOffice", "QuonsetGasStation", "FarmHouseA", "GreyMothersHouseA" };

        private const int SettleFrames = 30;
        private const float LoadTimeout = 120f;

        private readonly MelonLogger.Instance log;
        private int index;
        private string pending;
        private float startedAt;
        private int readyFrames;

        public bool IsBusy => pending != null;

        public HouseTeleport(MelonLogger.Instance log) => this.log = log;

        public bool CanGo => !IsBusy && !GameManager.m_BlockSceneTransition
            && GameManager.AllowedToSave(SaveState.InMemory);

        /// Inside a listed house: go to the next one. Anywhere else: go (back) to the current one.
        public string Go()
        {
            if (!CanGo) return "not possible right now, try again in a moment";

            int here = Array.IndexOf(Houses, GameManager.m_ActiveScene);
            if (here >= 0) index = (here + 1) % Houses.Length;
            return GoTo(Houses[index]);
        }

        public string GoTo(string house)
        {
            // The same fields LoadScene.PerformSceneLoad sets for a door to a unique interior.
            SceneTransitionData data = GameManager.m_SceneTransitionData;
            data.m_SpawnPointName = null;
            data.m_SpawnPointAudio = null;
            data.m_SceneLocationLocIDOverride = null;
            data.m_Location = null;
            data.m_PosBeforeInteriorLoad = Vector3.zero;
            data.m_ForceNextSceneLoadTriggerScene = null;
            data.m_SceneSaveFilenameNextLoad = house;

            pending = house;
            startedAt = Time.realtimeSinceStartup;
            readyFrames = 0;
            GameManager.LoadScene(house, data.m_SceneSaveFilenameCurrent);
            return $"loading {house}";
        }

        /// Called every frame; returns a message once the player has been placed or loading gave up.
        public string Update()
        {
            if (pending == null) return null;
            if (Time.realtimeSinceStartup - startedAt > LoadTimeout)
            {
                string failed = pending;
                pending = null;
                return $"could not load {failed}";
            }

            bool ready = GameManager.m_ActiveScene == pending
                && !GameManager.IsEmptySceneActive()
                && GameManager.GetPlayerTransform() != null
                && !GameManager.GetPlayerManagerComponent().IsTeleportPending();
            if (!ready)
            {
                readyFrames = 0;
                return null;
            }
            if (++readyFrames < SettleFrames) return null;

            string house = pending;
            pending = null;
            return PlacePlayer() ? $"you are in {house}" : $"{house}: no place to stand found";
        }

        private bool PlacePlayer()
        {
            // The scene's own starting position is fine as long as there is a floor under it.
            Vector3 player = GameManager.GetPlayerTransform().position;
            if (Space3D.Cast(player + Vector3.up, Vector3.down, 2f, out _)) return true;

            foreach (GearItem item in GearManager.m_Gear)
            {
                if (item == null || !item.gameObject.activeInHierarchy || item.m_InPlayerInventory || item.m_InsideContainer) continue;
                if (!Space3D.TryFindStandingPlace(item.transform.position, out Vector3 place)) continue;

                GameManager.GetPlayerManagerComponent().TeleportPlayer(place + Vector3.up * 0.05f, Quaternion.identity);
                log.Msg($"placed next to '{item.name}'");
                return true;
            }
            return false;
        }
    }
}
