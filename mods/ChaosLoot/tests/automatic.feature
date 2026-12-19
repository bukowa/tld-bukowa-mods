Feature: Buildings change by themselves
  Every building is a surprise on the first visit and then stays as it was found.

  Scenario: A surprise on the first visit, then always the same
    Given I have never been to "GreyMothersHouseA"
    And buildings change by themselves
    When I go to "GreyMothersHouseA"
    Then the house has changed by itself
    And every room and exit can be reached
    And no furniture is invisible
    And I remember how it looks
    When I go to "CampOffice"
    And I go to "GreyMothersHouseA"
    Then it looks as I remember it
    When I save and restart the game
    And buildings change by themselves
    And I go to "GreyMothersHouseA"
    Then it looks as I remember it

  Scenario: Off unless the save is on the list
    Given I have never been to "QuonsetGasStation"
    When I go to "QuonsetGasStation"
    And I remember how it looks
    And I go to "CampOffice"
    And buildings change by themselves
    And I go to "QuonsetGasStation"
    Then it looks as I remember it
