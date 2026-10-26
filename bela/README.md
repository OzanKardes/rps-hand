# bela/

C++ project for the Bela Gem (Arduino-style API): listens for the
"rock, paper, scissors, shoot" cadence, runs the game state machine, receives
the prediction over UART, and drives the servos.

Planned files:
- `render.cpp` – Bela entry point (setup / render / cleanup)
- `cadence` – audio cadence detection
- `state_machine` – idle twitch → listening → shoot → smug → reset
- `servo` – servo control and hand poses
- `uart_receive` – read predictions from the Pi
