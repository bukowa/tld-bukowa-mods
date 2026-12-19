Feature: Refurnishing a house
  The same walls, the same furniture, a different home. The player must never be locked in.

  Scenario Outline: <house> gets a new layout
    Given I am in "<house>"
    When I refurnish the house
    Then at least 60% of the furniture stands somewhere else
    And every room and exit can be reached
    When I go to "<other>"
    And I go to "<house>"
    Then the furniture stands where I left it

    Examples:
      | house             | other      |
      | CampOffice        | FarmHouseA |
      | QuonsetGasStation | FarmHouseA |
      | GreyMothersHouseA | CampOffice |
      | FarmHouseA        | CampOffice |
