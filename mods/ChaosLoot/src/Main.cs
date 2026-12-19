using System.Reflection;
using Il2Cpp;
using MelonLoader;
using UnityEngine;

[assembly: AssemblyTitle("ChaosLoot")]
[assembly: AssemblyVersion("0.1.0")]
[assembly: AssemblyFileVersion("0.1.0")]
[assembly: MelonInfo(typeof(ChaosLoot.Main), "ChaosLoot", "0.1.0", "buk", null)]
[assembly: System.Runtime.CompilerServices.InternalsVisibleTo("ChaosLoot.Tests")]
[assembly: MelonGame("Hinterland", "TheLongDark")]

namespace ChaosLoot
{
    /// Buildings change by themselves only in the saves listed in ChaosLoot.ini; the rest waits for a hotkey.
    public sealed class Main : MelonMod
    {
        // Given by test-game.bat. The game has no option for a real window and applies its own setting while loading.
        private static readonly bool ForceWindow = Environment.GetCommandLineArgs().Contains("-chaosloot-window");

        private Config config;

        internal Scatterer Scatterer { get; private set; }
        internal Furnisher Furnisher { get; private set; }
        internal HouseTeleport Teleport { get; private set; }
        internal FirstVisit FirstVisit { get; private set; }

        public override void OnInitializeMelon()
        {
            config = Config.Load(LoggerInstance);
            Scatterer = new Scatterer(config, LoggerInstance);
            Furnisher = new Furnisher(LoggerInstance);
            Teleport = new HouseTeleport(LoggerInstance);
            FirstVisit = new FirstVisit(config, Furnisher, Scatterer, LoggerInstance);
            LoggerInstance.Msg($"Loaded. {config.FurnishKey} = refurnish the house, {config.HouseKey} = go to a house, {config.ScatterKey} = scatter items, {config.UndoKey} = undo");
        }

        public override void OnUpdate()
        {
            try
            {
                if (ForceWindow && Screen.fullScreenMode != FullScreenMode.Windowed)
                    Screen.SetResolution(1280, 720, FullScreenMode.Windowed);

                if (!Teleport.IsBusy) FirstVisit.Update();
                string message = Teleport.IsBusy ? Teleport.Update() : HandleKeys();
                if (message == null) return;
                LoggerInstance.Msg(message);
                HUDMessage.AddMessage("ChaosLoot: " + message, 5f, true, true);
            }
            catch (Exception e)
            {
                LoggerInstance.Error(e);
            }
        }

        private string HandleKeys()
        {
            Func<string> action =
                Input.GetKeyDown(config.HouseKey) ? Teleport.Go
                : Input.GetKeyDown(config.FurnishKey) ? Furnisher.Furnish
                : Input.GetKeyDown(config.ScatterKey) ? Scatterer.Scatter
                : Input.GetKeyDown(config.UndoKey) ? Scatterer.Undo
                : null;
            if (action == null || GameManager.IsMainMenuActive() || GameManager.GetPlayerTransform() == null) return null;
            return action();
        }
    }
}
