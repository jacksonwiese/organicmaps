project(descriptions_tests)

set(SRC
  descriptions_tests.cpp
  places_wiki_tests.cpp
)

omim_add_test(${PROJECT_NAME} ${SRC} NO_PLATFORM_INIT)

target_link_libraries(${PROJECT_NAME} PRIVATE descriptions)
