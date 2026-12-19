Feature: Free destroying
  If furniture ends up in the way, the player can always remove it without paying for it.

  Scenario: Destroying a piece of furniture for free
    Given I am in "FarmHouseA"
    And I am decorating the house
    When I choose "Destroy (free)" on a piece of furniture with things on it
    Then it is gone at once
    And the things that stood on it do not hang in the air
    When I stop decorating
    And I go to "CampOffice"
    And I go to "FarmHouseA"
    Then the destroyed furniture is still gone
    When I save and restart the game
    And I go to "FarmHouseA"
    Then the destroyed furniture is still gone
