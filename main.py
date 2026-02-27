# gcode_gen.py
# Generates G-code for a Marlin-based liquid dispensing system.

from pathlib import Path
from dataclasses import dataclass

OUTPUT_DIR = Path('D:/Scripts')
OUTPUT_FILE = OUTPUT_DIR / 'dispense.gcode'

# MK3 physical axis limits (mm)
X_MAX = 250.0
Y_MAX = 210.0
Z_MAX = 210.0

# Placeholder dispense parameters - requires empirical calibration.
# At F300 (5 mm/s) and E5, the extruder runs for approximately one second.
DISPENSE_AMOUNT_MM = 5.0
DISPENSE_FEED_RATE = 300.0

TRAVEL_FEED_RATE = 3000.0
Z_FEED_RATE = 1000.0


@dataclass
class TubeGrid:
    """
    Defines a rectangular grid of tubes in the XY plane.

    Attributes:
        origin_x:   X coordinate of the first tube (mm).
        origin_y:   Y coordinate of the first tube (mm).
        count_x:    Number of tubes along the X axis.
        count_y:    Number of tubes along the Y axis.
        spacing_x:  Center-to-center spacing along X (mm).
        spacing_y:  Center-to-center spacing along Y (mm).
        z_height:   Z height at which the dispense tip sits above the tube (mm).
    """
    origin_x: float
    origin_y: float
    count_x: int
    count_y: int
    spacing_x: float
    spacing_y: float
    z_height: float

    def positions(self):
        """
        Generator yielding (x, y) coordinates for every tube in the grid,
        traversing in X-major order.
        """
        for row in range(self.count_y):
            for col in range(self.count_x):
                x = self.origin_x + col * self.spacing_x
                y = self.origin_y + row * self.spacing_y
                yield x, y


def validate_bounds(grid: TubeGrid, travel_z: float) -> None:
    """
    Verify that all tube positions and the travel Z height fall within
    the MK3's physical envelope. Raises ValueError on the first violation
    encountered, reporting the offending coordinate and limit.
    """
    if travel_z > Z_MAX:
        raise ValueError(
            f'travel_z ({travel_z}mm) exceeds Z_MAX ({Z_MAX}mm).')
    if grid.z_height > Z_MAX:
        raise ValueError(
            f'grid.z_height ({grid.z_height}mm) exceeds Z_MAX ({Z_MAX}mm).')
    if travel_z <= grid.z_height:
        raise ValueError(
            f'travel_z ({travel_z}mm) must exceed grid.z_height '
            f'({grid.z_height}mm) to ensure safe clearance.')

    for x, y in grid.positions():
        if x < 0 or x > X_MAX:
            raise ValueError(
                f'Tube at X{x:.3f} is outside X bounds [0, {X_MAX}]mm.')
        if y < 0 or y > Y_MAX:
            raise ValueError(
                f'Tube at Y{y:.3f} is outside Y bounds [0, {Y_MAX}]mm.')


def cmd_home() -> str:
    """Home all axes without triggering mesh bed leveling (Prusa-specific)."""
    return 'G28W'

def cmd_move(x: float = None, y: float = None, z: float = None,
             feed_rate: float = None) -> str:
    """
    Generate a G1 linear move to the specified coordinates.
    Omitted axes remain stationary. feed_rate is in mm/min.
    """
    parts = ['G1']
    if x is not None: parts.append(f'X{x:.3f}')
    if y is not None: parts.append(f'Y{y:.3f}')
    if z is not None: parts.append(f'Z{z:.3f}')
    if feed_rate is not None: parts.append(f'F{feed_rate:.1f}')
    if len(parts) == 1:
        raise ValueError('cmd_move called with no axis arguments.')
    return ' '.join(parts)

def cmd_move_x(x: float, feed_rate: float = None) -> str:
    return cmd_move(x=x, feed_rate=feed_rate)

def cmd_move_y(y: float, feed_rate: float = None) -> str:
    return cmd_move(y=y, feed_rate=feed_rate)

def cmd_move_z(z: float, feed_rate: float = None) -> str:
    return cmd_move(z=z, feed_rate=feed_rate)

def cmd_set_feed_rate(feed_rate: float) -> str:
    """Set the active feed rate (mm/min) without commanding movement."""
    return f'G1 F{feed_rate:.1f}'

# Adjust this to account for retraction distance
def cmd_dispense(amount_mm: float = DISPENSE_AMOUNT_MM,
                 feed_rate: float = DISPENSE_FEED_RATE) -> str:
    """
    Advance the extruder (pump) by amount_mm at the given feed rate.
    Requires M83 (relative extrusion mode) to be active.
    """
    return f'G1 E{amount_mm:.3f} F{feed_rate:.1f}'

def cmd_retract(amount_mm: float = DISPENSE_AMOUNT_MM,
                feed_rate: float = DISPENSE_FEED_RATE) -> str:
    """
    Retract the extruder by amount_mm to relieve pressure after dispensing.
    Requires M83 (relative extrusion mode) to be active.
    """
    return f'G1 E-{amount_mm:.3f} F{feed_rate:.1f}'

def generate_dispense_sequence(grid: TubeGrid,
                                travel_z: float,
                                amount_mm: float = DISPENSE_AMOUNT_MM) -> list[str]:
    """
    Generate G-code commands to dispense into every tube in a TubeGrid.

    Validates axis bounds before generating any output. The head travels at
    travel_z between tubes to clear obstructions, descends to grid.z_height
    above each tube to dispense, retracts, then raises before moving on.

    Args:
        grid:       TubeGrid instance defining the tube layout.
        travel_z:   Z height for safe travel between tubes (mm).
        amount_mm:  Extruder advance distance per dispense event (mm).
    """
    validate_bounds(grid, travel_z)

    commands = [f'; Dispense sequence - {grid.count_x}x{grid.count_y} grid']

    commands.append(cmd_move_z(travel_z, feed_rate=Z_FEED_RATE))
    commands.append('M400')

    for x, y in grid.positions():
        commands.append('')
        commands.append(f'; Tube at X{x:.3f} Y{y:.3f}')
        commands.append(cmd_move(x=x, y=y, feed_rate=TRAVEL_FEED_RATE))
        commands.append(cmd_move_z(grid.z_height, feed_rate=Z_FEED_RATE))
        commands.append('M400')

        commands.append(cmd_dispense(amount_mm))
        commands.append('M400')

        commands.append(cmd_retract(amount_mm))
        commands.append('M400')

        commands.append(cmd_move_z(travel_z, feed_rate=Z_FEED_RATE))

    return commands


def write_gcode(filepath: Path, commands: list[str]) -> None:
    filepath = Path(filepath)
    filepath.parent.mkdir(parents=True, exist_ok=True)
    with open(filepath, 'w', encoding='ascii', newline='\r\n') as f:
        for line in commands:
            f.write(line + '\n')


def main():
    grid = TubeGrid(
        origin_x=25.0,
        origin_y=25.0,
        count_x=10,
        count_y=4,
        spacing_x=25.0,
        spacing_y=25.0,
        z_height=10.0,
    )

    commands = [
        '; Tube grid dispense sequence',
        '; Generated by gcode_gen.py',
        '; estimated printing time (normal mode) = 0s',
        '; filament used [cm3] = 0',
        '',
        'G21',      # Set units to millimetres
        'G90',      # Absolute positioning for X, Y, Z
        'M83',      # Relative extrusion mode for E axis
        'M302 P1',  # Allow cold extrusion
        cmd_home(),
        'M400',
        '',
        *generate_dispense_sequence(grid, travel_z=30.0),
        '',
        'M84',
    ]

    write_gcode(OUTPUT_FILE, commands)
    print(f'G-code written to {OUTPUT_FILE}')


if __name__ == '__main__':
    main()