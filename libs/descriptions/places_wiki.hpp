#pragma once

#include <cstdint>
#include <mutex>
#include <string>
#include <string_view>
#include <unordered_map>
#include <vector>

class Reader;

namespace descriptions
{
// English Wikipedia intros for countries, capitals and big cities from places_wiki.bin
// (built by tools/python/places_wiki.py). They fill the gap when a place has no description
// in its mwm, e.g. in World.mwm which has no descriptions section.
// *NOTE* This class IS thread-safe.
class PlacesWiki
{
public:
  // Loads the file from platform resources on first use. The file is optional.
  PlacesWiki() = default;
  explicit PlacesWiki(Reader const & reader);

  /// @param[in] wikipediaTag  FMD_WIKIPEDIA value: "lang:Title".
  /// @returns HTML or empty string.
  std::string GetDescription(std::string_view wikipediaTag);

private:
  void Load(Reader const & reader);

  std::once_flag m_loaded;
  std::unordered_map<std::string, uint32_t> m_keyToEntry;
  // zlib-compressed HTML.
  std::vector<std::string> m_entries;
};
}  // namespace descriptions
