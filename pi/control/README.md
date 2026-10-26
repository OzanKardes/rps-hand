# pi/control/

Game state machine and servo driver. Servos use Pi 5 hardware PWM on GPIO
(PCA9685 board only if timing proves messy), powered from a separate 5V 3A
supply with shared ground.

Planned files:
- `state_machine` – idle twitch → listening → shoot → smug → reset
- `servo` – servo driver and hand poses
