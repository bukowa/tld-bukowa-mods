using System.Reflection;
using Il2Cpp;
using MelonLoader;
using UnityEngine;

[assembly: AssemblyTitle("TestRunner")]
[assembly: AssemblyVersion("0.1.0")]
[assembly: AssemblyFileVersion("0.1.0")]
[assembly: MelonInfo(typeof(TestRunner.Main), "TestRunner", "0.1.0", "buk", null)]
[assembly: MelonGame("Hinterland", "TheLongDark")]

namespace TestRunner
{
    /// Does nothing unless the game was started with -modtests=<folder> (see tools/game/run-tests.ps1).
    public sealed class Main : MelonMod
    {
        private const string Argument = "-modtests=";
        private const int WindowWidth = 1280;
        private const int WindowHeight = 720;
        private Run run;

        public override void OnInitializeMelon()
        {
            string argument = Environment.GetCommandLineArgs().FirstOrDefault(a => a.StartsWith(Argument));
            if (argument == null) return;
            run = new Run(argument[Argument.Length..], LoggerInstance);
        }

        public override void OnUpdate()
        {
            if (run == null) return;
            KeepPlaying();
            if (run.Advance()) return;
            run = null;
            Application.Quit();
        }

        /// The game runs in a window, possibly in the background, and the character must survive.
        private static void KeepPlaying()
        {
            Application.runInBackground = true;
            // The game applies the player's own display settings while starting.
            if (Screen.fullScreenMode != FullScreenMode.Windowed)
                Screen.SetResolution(WindowWidth, WindowHeight, FullScreenMode.Windowed);
            if (GameManager.m_PausedWhenFocusLost)
            {
                GameManager.m_IsPaused = false;
                GameManager.m_PausedWhenFocusLost = false;
            }
            if (GameManager.IsMainMenuActive() || GameManager.GetPlayerTransform() == null) return;
            Condition condition = GameManager.GetConditionComponent();
            if (condition != null) condition.m_Invulnerable = true;
        }
    }
}
