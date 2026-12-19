using Il2Cpp;
using MelonLoader;

namespace ChaosLoot
{
    /// Refurnishes a building and scatters its items when the player enters it for the first time.
    /// The game then saves the building, and from the next visit on nothing here touches it.
    internal sealed class FirstVisit
    {
        private const int SettleFrames = 10;
        private static readonly bool Testing = Environment.GetCommandLineArgs().Any(a => a.StartsWith("-modtests="));

        private readonly Config config;
        private readonly Furnisher furnisher;
        private readonly Scatterer scatterer;
        private readonly MelonLogger.Instance log;
        private string scene;
        private int readyFrames;

        /// During tests the player's settings do not count.
        internal bool EnabledInTest { get; set; }

        /// Name of the last building changed, for tests.
        internal string LastChanged { get; private set; }

        public FirstVisit(Config config, Furnisher furnisher, Scatterer scatterer, MelonLogger.Instance log)
        {
            this.config = config;
            this.furnisher = furnisher;
            this.scatterer = scatterer;
            this.log = log;
        }

        /// Called every frame.
        public void Update()
        {
            if (GameManager.IsMainMenuActive() || GameManager.IsEmptySceneActive() || GameManager.GetPlayerTransform() == null
                || GameManager.GetPlayerManagerComponent().IsTeleportPending() || !GameManager.AllowedToSave(SaveState.InMemory))
            {
                if (GameManager.IsMainMenuActive() || GameManager.IsEmptySceneActive() || GameManager.GetPlayerTransform() == null) scene = null;
                readyFrames = 0;
                return;
            }
            if (scene == GameManager.m_ActiveScene || ++readyFrames < SettleFrames) return;

            scene = GameManager.m_ActiveScene;
            if (!GameManager.GetWeatherComponent().IsIndoorScene()) return;
            bool visited = SaveGameSystem.m_DidSceneRestore;
            bool enabled = Testing ? EnabledInTest : config.IsAutomatic(SaveGameSystem.GetCurrentSaveName());
            log.Msg($"entered '{scene}', {(visited ? "visited before" : "first visit")}, automatic {(enabled ? "on" : "off")}");
            if (visited || !enabled) return;

            log.Msg(furnisher.Furnish());
            log.Msg(scatterer.Scatter());
            LastChanged = scene;
        }
    }
}
