Feature: Scattering items in a house
  Every run puts loose items in new places, but only where they make sense.

  Scenario Outline: Items land in sensible places in <house>
    Given I am in "<house>"
    When I scatter the items 10 times
    Then at least 90% of the items found a new place
    And nothing hangs in the air
    And nothing is stuck inside something else
    And the player can see and reach every item
    And no piece of furniture holds more than 30% of the items on furniture
    And I take pictures of the fullest furniture

    Examples:
      | house             |
      | CampOffice        |
      | QuonsetGasStation |
      | FarmHouseA        |
      | GreyMothersHouseA |

  Scenario: Items stay where they were put
    Given I am in "CampOffice"
    When I scatter the items
    And I go to "FarmHouseA"
    And I go to "CampOffice"
    Then every scattered item is where it was put

  Scenario: Undo puts everything back
    Given I am in "CampOffice"
    When I scatter the items
    And I undo the scattering
    Then every item is back in its original place
